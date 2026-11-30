import re
import json
import uuid
import datetime
from engines.prediction_engine import compute_batch_analytics
from engines.discount_engine import generate_discount_recommendations, apply_discount_approval
from engines.pos_engine import execute_fefo_sale

WORD_NUMBERS = {
    "ek": 1, "एक": 1, "one": 1,
    "don": 2, "do": 2, "दोन": 2, "दो": 2, "two": 2,
    "teen": 3, "तीन": 3, "three": 3,
    "char": 4, "चार": 4, "four": 4,
    "pach": 5, "paanch": 5, "पाच": 5, "पांच": 5, "five": 5,
    "saha": 6, "chhe": 6, "सहा": 6, "छह": 6, "six": 6,
    "saat": 7, "सात": 7, "seven": 7,
    "aath": 8, "आठ": 8, "eight": 8,
    "nau": 9, "नऊ": 9, "नौ": 9, "nine": 9,
    "daha": 10, "das": 10, "दहा": 10, "दस": 10, "ten": 10,
    "pandhra": 15, "pandrah": 15, "पंधरा": 15, "पंद्रह": 15, "fifteen": 15,
    "vees": 20, "bees": 20, "वीस": 20, "बीस": 20, "twenty": 20,
    "pachvees": 25, "pachchis": 25, "पंचवीस": 25, "पच्चीस": 25, "twenty five": 25,
    "tees": 30, "तीस": 30, "thirty": 30,
    "chalis": 40, "चाळीस": 40, "चालीस": 40, "forty": 40,
    "pannas": 50, "pachas": 50, "पन्नास": 50, "पचास": 50, "fifty": 50,
    "shambhar": 100, "sau": 100, "ek she": 100, "शंभर": 100, "सौ": 100, "hundred": 100,
    "don she": 200, "do sau": 200, "दोनशे": 200, "दो सौ": 200,
    "pachshe": 500, "paanch sau": 500, "पाचशे": 500, "पांच सौ": 500,
}

MONTH_MAP = {
    "jan": 1, "january": 1, "जानेवारी": 1, "जनवरी": 1,
    "feb": 2, "february": 2, "फेब्रुवारी": 2, "फरवरी": 2,
    "mar": 3, "march": 3, "मार्च": 3,
    "apr": 4, "april": 4, "एप्रिल": 4, "अप्रैल": 4,
    "may": 5, "मे": 5, "मई": 5,
    "jun": 6, "june": 6, "जून": 6,
    "jul": 7, "july": 7, "जुलै": 7, "जुलाई": 7,
    "aug": 8, "august": 8, "ऑगस्ट": 8, "अगस्त": 8,
    "sep": 9, "sept": 9, "september": 9, "सप्टेंबर": 9, "सितंबर": 9,
    "oct": 10, "october": 10, "ऑक्टोबर": 10, "अक्टूबर": 10,
    "nov": 11, "november": 11, "नोव्हेंबर": 11, "नवंबर": 11,
    "dec": 12, "december": 12, "डिसेंबर": 12, "दिसंबर": 12,
}


def normalize_retail_text(raw_text):
    lower = raw_text.strip().lower()
    dev_digits = str.maketrans("०१२३४५६७८९", "0123456789")
    lower = lower.translate(dev_digits)
    for word, num in sorted(WORD_NUMBERS.items(), key=lambda x: -len(x[0])):
        lower = re.sub(rf"\b{re.escape(word)}\b", str(num), lower)
    return lower


def extract_dates(norm_text):
    today = datetime.date.today()
    mfg_date = None
    expiry_date = None

    if any(k in norm_text for k in ["udya", "kal expire", "उद्या", "कल expire", "tomorrow", "उद्या expire"]):
        expiry_date = (today + datetime.timedelta(days=1)).isoformat()

    date_matches = list(re.finditer(
        r"(\d{1,2})\s*(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|जानेवारी|जनवरी|फेब्रुवारी|फरवरी|मार्च|एप्रिल|अप्रैल|मे|जून|जुलै|जुलाई|ऑगस्ट|अगस्त|सप्टेंबर|सितंबर|ऑक्टोबर|अक्टूबर|नोव्हेंबर|नवंबर|डिसेंबर|दिसंबर)\s*(20\d{2})?",
        norm_text
    ))
    for m in date_matches:
        day = int(m.group(1))
        mon = MONTH_MAP.get(m.group(2), today.month)
        yr = int(m.group(3)) if m.group(3) else today.year
        try:
            iso = datetime.date(yr, mon, day).isoformat()
        except ValueError:
            continue
        prefix_ctx = norm_text[max(0, m.start() - 25):m.start()]
        if any(w in prefix_ctx for w in ["mfg", "manufactur", "बनव", "उत्पादन"]):
            mfg_date = iso
        elif any(w in prefix_ctx for w in ["exp", "expiry", "एक्सपायरी", "संप"]):
            expiry_date = iso
        else:
            if not expiry_date:
                expiry_date = iso

    iso_matches = re.findall(r"(20\d{2}-\d{2}-\d{2})", norm_text)
    for iso in iso_matches:
        if not expiry_date:
            expiry_date = iso
        elif not mfg_date:
            mfg_date = iso

    return mfg_date, expiry_date


def match_product_from_db(conn, user_id, norm_text):
    products = conn.execute("SELECT * FROM products WHERE user_id = ?", (user_id,)).fetchall()
    best = None
    best_len = 0
    for p in products:
        candidates = [p["name"].lower()] + [a.strip().lower() for a in (p["aliases"] or "").split(",") if a.strip()]
        for c in candidates:
            if c and c in norm_text and len(c) > best_len:
                best = p
                best_len = len(c)
    return best


def parse_voice_command(conn, user_id, transcript, language="en", confidence=0.95):
    """
    Comprehensive Multilingual Conversational & Transactional Parser.
    Handles:
    - ADD_BATCH (adding new products/batches & expiry dates via voice)
    - RECORD_SALE (voice FEFO sales deductions)
    - APPROVE_DISCOUNT (voice discount confirmation)
    - GENERATE_REPORT (voice Excel download)
    - SEND_WHATSAPP_SUMMARY (voice WhatsApp report trigger)
    - QUERY_STOCK (remaining stock, product-specific stock, valuation)
    - QUERY_SALES_PROFIT (today's sales, revenue, gross profit)
    - QUERY_DISCOUNTS (which products need discounts)
    - CHECK_EXPIRY (expiring tomorrow, critical batches, highest expiry risk)
    - QUERY_STATUS (full store overview / aaj dukanaat kay paristhiti aahe)
    """
    norm = normalize_retail_text(transcript)
    today = datetime.date.today()
    matched_prod = match_product_from_db(conn, user_id, norm)

    bcode_match = re.search(r"\b(bch\d{2,4})\b", norm)
    batch_code = bcode_match.group(1).upper() if bcode_match else None

    cp_match = re.search(r"(?:cost(?:\s*price)?|खरेदी|खरीद|cp)\s*(?:is|aahe|आहे|है|:)?\s*(?:rs\.?|₹)?\s*(\d+(?:\.\d+)?)", norm)
    sp_match = re.search(r"(?:selling(?:\s*price)?|विक्री|बेच|sp|kimat|किंमत|कीमत|price)\s*(?:is|aahe|आहे|है|:)?\s*(?:rs\.?|₹)?\s*(\d+(?:\.\d+)?)", norm)

    cost_price = float(cp_match.group(1)) if cp_match else None
    selling_price = float(sp_match.group(1)) if sp_match else None

    qty_match = re.search(r"(\d+)\s*(?:packet|packets|पॅकेट|पैकेट|units|unit|nag|नग|पीस|pieces|peti|box|bottle|bottles|parle|bread|yogurt|milk|juice|apple|chips|paneer)", norm)
    if not qty_match:
        qty_match = re.search(r"(?:aaj|आज|add|sold|विक्री|बिक्री|विकले|बेचे)\s+(\d+)", norm)
    quantity = int(qty_match.group(1)) if qty_match else None

    mfg_date, expiry_date = extract_dates(norm)

    intent = "QUERY_STATUS"
    requires_confirmation = False
    uncertain_fields = []
    clarifying_question = None

    if any(w in norm for w in ["excel", "report download", "csv", "रिपोर्ट डाउनलोड", "एक्सल"]):
        intent = "GENERATE_REPORT"
    elif any(w in norm for w in ["whatsapp", "व्हाट्सएप", "व्हॉट्सॲप", "send summary", "रिपोर्ट पाठव"]):
        intent = "SEND_WHATSAPP_SUMMARY"
    elif any(w in norm for w in ["approve", "apply discount", "मंजूर", "हो लावा", "discount लावा", "डिस्काउंट लगाओ"]):
        intent = "APPROVE_DISCOUNT"
        requires_confirmation = True
    elif any(w in norm for w in ["aale", "आले", "आए", "add", "नवीन", "नया", "stock aala", "माल आला", "expiry date"]):
        intent = "ADD_BATCH"
        requires_confirmation = True
    elif any(w in norm for w in ["vikri", "विक्री", "बिक्री", "vikle", "बेचे", "sold", "sell", "checkout", "बिल"]) and not any(q in norm for q in ["kiti", "किती", "कितनी", "how much", "report", "profit", "नफा", "मुनाफा"]):
        intent = "RECORD_SALE"
        requires_confirmation = True
    elif any(w in norm for w in ["profit", "नफा", "मुनाफा", "कमाई", "how much did i sell", "kiti vikri", "किती विक्री", "कितनी बिक्री", "today's sales"]):
        intent = "QUERY_SALES_PROFIT"
    elif any(w in norm for w in ["need discount", "which products need discount", "डिस्काउंट", "सवलत", "छूट", "clearance"]):
        intent = "QUERY_DISCOUNTS"
    elif any(w in norm for w in ["expire", "expiry", "एक्सपायरी", "संपणार", "खराब", "critical", "tomorrow", "उद्या", "कल", "highest risk"]):
        intent = "CHECK_EXPIRY"
    elif any(w in norm for w in ["remaining", "shillak", "शिल्लक", "बाकी", "बचा", "how much stock", "available stock", "माल शिल्लक"]):
        intent = "QUERY_STOCK"
    else:
        intent = "QUERY_STATUS"

    product_name = matched_prod["name"] if matched_prod else None
    if not product_name and intent in ("ADD_BATCH", "RECORD_SALE"):
        m_new = re.search(r"\d+\s+([a-zA-Z\u0900-\u097F\-]+)", norm)
        product_name = m_new.group(1).title() if m_new else "New Grocery Item"

    default_cp = 10.0
    default_sp = 12.0
    if matched_prod:
        b_ref = conn.execute("SELECT cost_price, selling_price FROM batches WHERE user_id=? AND product_id=? LIMIT 1", (user_id, matched_prod["id"])).fetchone()
        if b_ref:
            default_cp = b_ref["cost_price"]
            default_sp = b_ref["selling_price"]

    extracted = {
        "product_id": matched_prod["id"] if matched_prod else None,
        "product_name": product_name or "All Store Inventory",
        "brand": matched_prod["brand"] if matched_prod else "Local Supplier",
        "category": matched_prod["category"] if matched_prod else "Groceries",
        "batch_code": batch_code or f"BCH{uuid.uuid4().hex[:3].upper()}",
        "quantity": quantity if quantity is not None else 10,
        "cost_price": cost_price if cost_price is not None else default_cp,
        "selling_price": selling_price if selling_price is not None else default_sp,
        "mfg_date": mfg_date or today.isoformat(),
        "received_date": today.isoformat(),
        "expiry_date": expiry_date or (today + datetime.timedelta(days=15)).isoformat(),
        "filter_tomorrow": any(w in norm for w in ["tomorrow", "उद्या", "कल"])
    }

    if confidence < 0.72 or (intent in ("ADD_BATCH", "RECORD_SALE") and quantity is None):
        uncertain_fields.append("quantity")
        if language == "mr":
            clarifying_question = f"Batch quantity {extracted['quantity']} pakadli aahe, confirm karu ka?"
        elif language == "hi":
            clarifying_question = f"Batch quantity {extracted['quantity']} pakdi hai, confirm karun kya?"
        else:
            clarifying_question = f"Detected quantity as {extracted['quantity']} units — please confirm or edit before saving."

    if intent == "ADD_BATCH" and expiry_date is None:
        uncertain_fields.append("expiry_date")
        if not clarifying_question:
            if language == "mr":
                clarifying_question = f"Expiry date {extracted['expiry_date']} ghetli aahe, barobar aahe ka?"
            elif language == "hi":
                clarifying_question = f"Expiry date {extracted['expiry_date']} rakhi hai, sahi hai kya?"
            else:
                clarifying_question = f"No expiry date spoken — defaulted to {extracted['expiry_date']}. Confirm?"

    response_payload = {
        "ok": True,
        "transcript": transcript,
        "normalized_text": norm,
        "language": language,
        "confidence": round(confidence, 2),
        "intent": intent,
        "requires_confirmation": requires_confirmation,
        "extracted": extracted,
        "uncertain_fields": uncertain_fields,
        "clarifying_question": clarifying_question,
    }

    if not requires_confirmation:
        exec_res = execute_voice_action(conn, user_id, intent, extracted, language, transcript, acted_by="Voice Assistant")
        response_payload.update(exec_res)
    else:
        response_payload["spoken_reply"] = build_confirmation_prompt(intent, extracted, language, clarifying_question)

    return response_payload


def build_confirmation_prompt(intent, ext, lang, clarifying_q=None):
    if clarifying_q:
        return clarifying_q
    if intent == "ADD_BATCH":
        if lang == "mr":
            return f"{ext['quantity']} {ext['product_name']} (Cost ₹{ext['cost_price']}, Selling ₹{ext['selling_price']}, Expiry {ext['expiry_date']}) तुमच्या बझार इन्व्हेंटरीमध्ये add करायचे का? Confirm करा."
        elif lang == "hi":
            return f"{ext['quantity']} {ext['product_name']} (Cost ₹{ext['cost_price']}, Selling ₹{ext['selling_price']}, Expiry {ext['expiry_date']}) आपकी इन्वेंटरी में जोड़ें? Confirm करें।"
        return f"Ready to add {ext['quantity']} units of {ext['product_name']} (Cost ₹{ext['cost_price']}, Selling ₹{ext['selling_price']}, Expiry {ext['expiry_date']}). Confirm to save."
    elif intent == "RECORD_SALE":
        if lang == "mr":
            return f"{ext['quantity']} {ext['product_name']} ची विक्री FEFO पद्धतीने नोंदवायची का?"
        elif lang == "hi":
            return f"{ext['quantity']} {ext['product_name']} की बिक्री FEFO से दर्ज करें?"
        return f"Ready to record FEFO sale of {ext['quantity']} units of {ext['product_name']}. Confirm?"
    elif intent == "APPROVE_DISCOUNT":
        if lang == "mr":
            return "Critical batches वर margin-guarded clearance discount लागू करायचा का?"
        elif lang == "hi":
            return "Critical batches पर margin-guarded clearance discount लागू करें?"
        return "Apply margin-guarded clearance discount on top critical batch?"
    return "Please confirm this action."


def execute_voice_action(conn, user_id, intent, extracted, language="en", transcript="", acted_by="Shopkeeper"):
    today = datetime.date.today()
    now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    batches = compute_batch_analytics(conn, user_id)
    recs = generate_discount_recommendations(conn, user_id)

    spoken_reply = ""
    action_result = {}
    undo_payload = {}

    if intent == "ADD_BATCH":
        prod_id = extracted.get("product_id")
        if not prod_id:
            existing_p = conn.execute("SELECT id FROM products WHERE user_id = ? AND lower(name) = ?", (user_id, extracted["product_name"].lower())).fetchone()
            if existing_p:
                prod_id = existing_p["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO products (user_id, name, brand, category, supplier, aliases, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, extracted["product_name"], extracted.get("brand", "Local"), extracted.get("category", "Groceries"), "Voice Supplier", extracted["product_name"].lower(), now_ts)
                )
                prod_id = cur.lastrowid

        bcode = extracted.get("batch_code") or f"BCH{uuid.uuid4().hex[:3].upper()}"
        exists = conn.execute("SELECT id FROM batches WHERE user_id = ? AND batch_code = ?", (user_id, bcode)).fetchone()
        if exists:
            bcode = f"{bcode}-{uuid.uuid4().hex[:2].upper()}"

        cur = conn.execute("""
            INSERT INTO batches (user_id, batch_code, product_id, quantity, cost_price, selling_price, mfg_date, received_date, expiry_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, bcode, prod_id, int(extracted["quantity"]), float(extracted["cost_price"]),
            float(extracted["selling_price"]), extracted["mfg_date"], extracted["received_date"],
            extracted["expiry_date"], now_ts
        ))
        new_batch_id = cur.lastrowid
        conn.commit()
        undo_payload = {"type": "DELETE_BATCH", "batch_id": new_batch_id}
        action_result = {"batch_code": bcode, "product_name": extracted["product_name"], "quantity": extracted["quantity"]}

        if language == "mr":
            spoken_reply = f"छान! {extracted['quantity']} {extracted['product_name']} (Batch {bcode}, Expiry {extracted['expiry_date']}) तुमच्या बझार इन्व्हेंटरीमध्ये यशस्वीरित्या सेव्ह केले आहे."
        elif language == "hi":
            spoken_reply = f"बहुत बढ़िया! {extracted['quantity']} {extracted['product_name']} (Batch {bcode}, Expiry {extracted['expiry_date']}) आपकी इन्वेंटरी में सफलतापूर्वक जोड़ दिया गया है।"
        else:
            spoken_reply = f"Done! Added {extracted['quantity']} units of {extracted['product_name']} under batch {bcode} expiring {extracted['expiry_date']} to your store."

    elif intent == "RECORD_SALE":
        prod_id = extracted.get("product_id")
        if not prod_id:
            p = conn.execute("SELECT id FROM products WHERE user_id = ? AND lower(name) LIKE ?", (user_id, f"%{extracted['product_name'].lower()}%")).fetchone()
            prod_id = p["id"] if p else None

        sale_res = execute_fefo_sale(
            conn,
            user_id=user_id,
            product_id=prod_id,
            qty_to_sell=int(extracted["quantity"]),
            request_token=f"VOICE-U{user_id}-{uuid.uuid4().hex[:8].upper()}",
            source="VOICE_POS"
        )
        action_result = sale_res
        if not sale_res.get("ok"):
            spoken_reply = sale_res.get("error", "Could not complete sale.")
        else:
            if language == "mr":
                spoken_reply = f"विक्री नोंदवली! {sale_res['qty_sold']} {extracted['product_name']} FEFO पद्धतीने वजा केले. एकूण बिल ₹{sale_res['total_revenue']} आणि Gross Profit ₹{sale_res['gross_profit']}."
            elif language == "hi":
                spoken_reply = f"बिक्री दर्ज हो गई! {sale_res['qty_sold']} {extracted['product_name']} FEFO से घटाए गए। कुल बिल ₹{sale_res['total_revenue']} और Gross Profit ₹{sale_res['gross_profit']}।"
            else:
                spoken_reply = f"Sale recorded via FEFO! Deducted {sale_res['qty_sold']} units of {extracted['product_name']} for ₹{sale_res['total_revenue']} (Gross Profit: ₹{sale_res['gross_profit']})."

    elif intent == "APPROVE_DISCOUNT":
        crit_recs = [r for r in recs if r["days_left"] >= 0 and not r["already_applied"]]
        if not crit_recs:
            spoken_reply = "सर्व पात्र उत्पादनांवर आधीच सवलत लागू आहे." if language == "mr" else ("सभी पात्र उत्पादों पर पहले से डिस्काउंट लागू है।" if language == "hi" else "All eligible clearance discounts are already applied.")
        else:
            top = crit_recs[0]
            res = apply_discount_approval(conn, user_id, top["batch_id"], acted_by="Voice Assistant")
            action_result = res
            if res.get("ok"):
                if language == "mr":
                    spoken_reply = f"{res['product_name']} वर {res['discount_pct']}% clearance discount मंजूर केला आहे. नवीन किंमत ₹{res['new_price']} असून ₹{res['margin_preserved']} मार्जिन सुरक्षित राहिला आहे."
                elif language == "hi":
                    spoken_reply = f"{res['product_name']} पर {res['discount_pct']}% clearance discount लागू कर दिया गया है। नई कीमत ₹{res['new_price']} है और ₹{res['margin_preserved']} मार्जिन सुरक्षित है।"
                else:
                    spoken_reply = f"Approved {res['discount_pct']}% clearance discount on {res['product_name']}. New price is ₹{res['new_price']}, preserving ₹{res['margin_preserved']} margin above cost."
            else:
                spoken_reply = res.get("error", "Discount approval failed.")

    elif intent == "GENERATE_REPORT":
        action_result = {"download_url": "/export/xlsx"}
        if language == "mr":
            spoken_reply = "तुमचा आजचा multi-tab Excel ऑडिट रिपोर्ट तयार आहे. डाउनलोड सुरू होत आहे."
        elif language == "hi":
            spoken_reply = "आपकी आज की multi-tab Excel ऑडिट रिपोर्ट तैयार है। डाउनलोड शुरू हो रहा है।"
        else:
            spoken_reply = "Your formatted multi-tab Excel business audit report is ready and downloading now."

    elif intent == "SEND_WHATSAPP_SUMMARY":
        from engines.whatsapp_engine import send_whatsapp_business_summary
        wa_res = send_whatsapp_business_summary(conn, user_id=user_id, message_type="ON_DEMAND_VOICE")
        action_result = wa_res
        if language == "mr":
            spoken_reply = f"तुमच्या WhatsApp नंबरवर ({wa_res['recipient']}) आजचा संपूर्ण बिझनेस रिपोर्ट पाठवला आहे."
        elif language == "hi":
            spoken_reply = f"आपके WhatsApp नंबर ({wa_res['recipient']}) पर आज की पूरी बिज़नेस रिपोर्ट भेज दी गई है।"
        else:
            spoken_reply = f"Dispatched live WhatsApp business intelligence report to {wa_res['recipient']}."

    elif intent == "QUERY_STOCK":
        if extracted.get("product_id"):
            p_batches = [b for b in batches if b["product_id"] == extracted["product_id"]]
            qty_sum = sum(b["quantity"] for b in p_batches)
            val_sum = round(sum(b["total_cost_value"] for b in p_batches), 2)
            if language == "mr":
                spoken_reply = f"तुमच्या दुकानात {extracted['product_name']} चे एकूण {qty_sum} units ({len(p_batches)} batches, खरेदी मूल्य ₹{val_sum}) शिल्लक आहेत."
            elif language == "hi":
                spoken_reply = f"आपकी दुकान में {extracted['product_name']} के कुल {qty_sum} units ({len(p_batches)} batches, लागत मूल्य ₹{val_sum}) शेष हैं।"
            else:
                spoken_reply = f"You have {qty_sum} units of {extracted['product_name']} across {len(p_batches)} batches (cost valuation ₹{val_sum})."
        else:
            total_units = sum(b["quantity"] for b in batches)
            total_val = round(sum(b["total_cost_value"] for b in batches), 2)
            if language == "mr":
                spoken_reply = f"सध्या तुमच्या दुकानात {len(batches)} active batches मध्ये एकूण {total_units} units माल शिल्लक आहे (एकूण खरेदी मूल्य ₹{total_val})."
            elif language == "hi":
                spoken_reply = f"अभी आपकी दुकान में {len(batches)} active batches में कुल {total_units} units स्टॉक बचा है (कुल लागत मूल्य ₹{total_val})।"
            else:
                spoken_reply = f"You currently have {total_units} total units remaining across {len(batches)} active batches (cost valuation ₹{total_val})."

    elif intent == "QUERY_SALES_PROFIT":
        today_sales = conn.execute(
            "SELECT COALESCE(SUM(total_amount),0) AS rev, COALESCE(SUM(gross_profit),0) AS gp, COALESCE(SUM(qty_sold),0) AS units FROM sales WHERE user_id = ? AND date(sold_at) = date(?)",
            (user_id, today.isoformat())
        ).fetchone()
        if language == "mr":
            spoken_reply = f"आज एकूण {today_sales['units']} units मालाची विक्री झाली असून एकूण उत्पन्न ₹{round(today_sales['rev'], 2)} आणि अंदाजे Gross Profit ₹{round(today_sales['gp'], 2)} आहे."
        elif language == "hi":
            spoken_reply = f"आज कुल {today_sales['units']} units माल की बिक्री हुई है, जिससे ₹{round(today_sales['rev'], 2)} की बिक्री और ₹{round(today_sales['gp'], 2)} का Gross Profit हुआ है।"
        else:
            spoken_reply = f"Today you sold {today_sales['units']} units generating ₹{round(today_sales['rev'], 2)} in revenue and ₹{round(today_sales['gp'], 2)} in gross profit."

    elif intent == "QUERY_DISCOUNTS":
        urg_recs = [r for r in recs if r["status"] in ("Critical", "Warning")][:4]
        if not urg_recs:
            spoken_reply = "सध्या कोणत्याही मालावर तातडीच्या सवलतीची गरज नाही." if language == "mr" else ("अभी किसी भी उत्पाद पर तत्काल छूट की आवश्यकता नहीं है।" if language == "hi" else "No products urgently require clearance discounts right now.")
        else:
            summary_list = ", ".join(f"{r['product_name']} ({r['effective_discount_pct']}% OFF → ₹{r['new_clearance_price']})" for r in urg_recs)
            if language == "mr":
                spoken_reply = f"पुढील {len(urg_recs)} उत्पादनांवर margin-guarded discount लावण्याची शिफारस आहे: {summary_list}."
            elif language == "hi":
                spoken_reply = f"निम्नलिखित {len(urg_recs)} उत्पादों पर margin-guarded discount लगाने की सलाह है: {summary_list}।"
            else:
                spoken_reply = f"I recommend margin-guarded clearance discounts on {len(urg_recs)} items: {summary_list}."

    elif intent == "CHECK_EXPIRY":
        if extracted.get("filter_tomorrow"):
            tmw = [b for b in batches if b["days_left"] == 1]
            names = ", ".join(f"{b['product_name']} ({b['quantity']} units)" for b in tmw) or ("कोणतेही नाही" if language == "mr" else ("कोई नहीं" if language == "hi" else "none"))
            if language == "mr":
                spoken_reply = f"उद्या एक्सपायर होणारे {len(tmw)} बॅचेस आहेत: {names}."
            elif language == "hi":
                spoken_reply = f"कल एक्सपायर होने वाले {len(tmw)} बैच हैं: {names}।"
            else:
                spoken_reply = f"You have {len(tmw)} batch(es) expiring tomorrow: {names}."
        else:
            crit_batches = [b for b in batches if b["status"] in ("Expired", "Critical")]
            warn_batches = [b for b in batches if b["status"] == "Warning"]
            crit_names = ", ".join(f"{b['product_name']} ({b['days_left']}d)" for b in crit_batches[:4]) or "None"
            if language == "mr":
                spoken_reply = f"सध्या {len(crit_batches)} batches critical/expired आहेत: {crit_names}. तसेच {len(warn_batches)} batches पुढील १५ दिवसांत expire होणार आहेत."
            elif language == "hi":
                spoken_reply = f"अभी {len(crit_batches)} batches critical/expired हैं: {crit_names}। इसके अलावा {len(warn_batches)} batches अगले 15 दिनों में expire होने वाले हैं।"
            else:
                spoken_reply = f"You have {len(crit_batches)} critical or expired batches: {crit_names}, plus {len(warn_batches)} warning batches expiring within 15 days."

    else:  # QUERY_STATUS
        total_batches = len(batches)
        total_units = sum(b["quantity"] for b in batches)
        crit_batches = [b for b in batches if b["status"] in ("Expired", "Critical")]
        val_at_risk = round(sum(b["value_at_risk"] for b in batches), 2)
        today_sales = conn.execute(
            "SELECT COALESCE(SUM(total_amount),0) AS rev, COALESCE(SUM(gross_profit),0) AS gp, COALESCE(SUM(qty_sold),0) AS units FROM sales WHERE user_id = ? AND date(sold_at) = date(?)",
            (user_id, today.isoformat())
        ).fetchone()

        if total_batches == 0:
            if language == "mr":
                spoken_reply = "तुमच्या नवीन खात्यात सध्या ० बॅचेस आहेत. व्हॉइस कमांडने नवीन माल जोडा किंवा Dashboard वरून Sample Bazar Data लोड करा."
            elif language == "hi":
                spoken_reply = "आपके नए खाते में अभी 0 बैच हैं। वॉइस कमांड से नया स्टॉक जोड़ें या Dashboard से Sample Bazar Data लोड करें।"
            else:
                spoken_reply = "Your store currently has 0 batches. Add stock via voice or click 'Load Sample Kirana Data' on the Dashboard."
        else:
            top_rec = next((r for r in recs if r["days_left"] >= 0), None)
            rec_hint = (
                f"I recommend a {top_rec['effective_discount_pct']}% clearance discount on {top_rec['product_name']} at ₹{top_rec['new_clearance_price']}, preserving ₹{top_rec['margin_preserved']} gross margin above your ₹{top_rec['cost_price']} unit cost."
                if top_rec else ""
            )
            crit_list = ", ".join(f"{b['product_name']} ({b['days_left']}d left)" for b in crit_batches[:3]) or "None"

            if language == "mr":
                spoken_reply = (
                    f"आज तुमच्या दुकानात {total_batches} active batches ({total_units} units) आहेत. "
                    f"{len(crit_batches)} critical batches (₹{val_at_risk} धोक्यात): {crit_list}. "
                    f"आजची विक्री ₹{round(today_sales['rev'], 2)} आणि Gross Profit ₹{round(today_sales['gp'], 2)} आहे. "
                    + (f"{top_rec['product_name']} वर {top_rec['effective_discount_pct']}% discount लावून ₹{top_rec['new_clearance_price']} ला विकण्याची शिफारस आहे." if top_rec else "")
                )
            elif language == "hi":
                spoken_reply = (
                    f"आज आपकी दुकान में {total_batches} active batches ({total_units} units) हैं। "
                    f"{len(crit_batches)} critical batches (₹{val_at_risk} जोखिम में): {crit_list}। "
                    f"आज की बिक्री ₹{round(today_sales['rev'], 2)} और Gross Profit ₹{round(today_sales['gp'], 2)} है। "
                    + (f"{top_rec['product_name']} पर {top_rec['effective_discount_pct']}% discount लगाकर ₹{top_rec['new_clearance_price']} में बेचने की सलाह है।" if top_rec else "")
                )
            else:
                spoken_reply = (
                    f"You have {total_batches} active batches ({total_units} units): {len(crit_batches)} critical batches worth ₹{val_at_risk} at risk — {crit_list}. "
                    f"Today's revenue is ₹{round(today_sales['rev'], 2)} with ₹{round(today_sales['gp'], 2)} gross profit. {rec_hint}"
                )

    conn.execute("""
        INSERT INTO voice_audit_logs (user_id, user_name, language, transcript, intent, extracted_json, execution_status, undo_payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'EXECUTED', ?, ?)
    """, (user_id, acted_by, language, transcript or intent, intent, json.dumps(extracted), json.dumps(undo_payload), now_ts))
    conn.commit()

    return {
        "ok": True,
        "intent": intent,
        "spoken_reply": spoken_reply,
        "result": action_result,
        "can_undo": bool(undo_payload)
    }
