import os
import json
import datetime
import functools
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, jsonify, send_file, Response, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db, ensure_user_settings, seed_sample_bazar_for_user
from engines.prediction_engine import compute_batch_analytics
from engines.discount_engine import generate_discount_recommendations, apply_discount_approval
from engines.pos_engine import execute_fefo_sale
from engines.voice_engine import parse_voice_command, execute_voice_action
from engines.whatsapp_engine import send_whatsapp_business_summary
from engines.report_engine import generate_excel_workbook, generate_inventory_csv, generate_sales_csv

app = Flask(__name__)
app.secret_key = os.environ.get("DEME_SECRET_KEY", "deme-voice-first-multitenant-2026-secret")

init_db()

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    scheduler = BackgroundScheduler(daemon=True)

    def scheduled_daily_whatsapp_job():
        conn = get_db()
        try:
            users = conn.execute("SELECT id FROM users WHERE whatsapp_opt_in = 1").fetchall()
            for u in users:
                send_whatsapp_business_summary(conn, user_id=u["id"], message_type="SCHEDULED_8AM_REPORT")
        finally:
            conn.close()

    scheduler.add_job(scheduled_daily_whatsapp_job, "cron", hour=8, minute=0, id="daily_whatsapp_8am", replace_existing=True)
    scheduler.start()
except Exception:
    pass

UI_TRANSLATIONS = {
    "en": {
        "nav_dashboard": "Dashboard",
        "nav_inventory": "Inventory",
        "nav_pos": "Sales / POS",
        "nav_alerts": "Expiry Alerts",
        "nav_discounts": "Discount Recommendations",
        "nav_assistant": "AI Business Assistant",
        "nav_whatsapp": "WhatsApp Reports",
        "nav_reports": "Reports & Exports",
        "nav_settings": "Settings & Profile",
        "hero_title": "Smarter Inventory. Less Expiry. Better Decisions.",
        "hero_sub": "Voice-first AI grocery intelligence, 30-day velocity forecasting, margin-guarded markdowns, and automated WhatsApp reporting.",
        "kpi_batches": "Total Batches",
        "kpi_at_risk": "At Risk",
        "kpi_critical": "Critical",
        "kpi_val_risk": "Estimated Stock at Risk",
        "kpi_profit": "Today's Gross Profit",
        "voice_btn": "DEME Voice AI",
        "lang_label": "English"
    },
    "mr": {
        "nav_dashboard": "डॅशबोर्ड (Dashboard)",
        "nav_inventory": "इन्व्हेंटरी (Inventory)",
        "nav_pos": "विक्री / POS काउंटर",
        "nav_alerts": "एक्सपायरी अलर्ट्स",
        "nav_discounts": "सवलत शिफारसी (Discounts)",
        "nav_assistant": "AI बिझनेस असिस्टंट",
        "nav_whatsapp": "WhatsApp रिपोर्ट्स",
        "nav_reports": "रिपोर्ट्स आणि Excel",
        "nav_settings": "सेटिंग्ज आणि प्रोफाइल",
        "hero_title": "स्मार्ट इन्व्हेंटरी. कमी एक्सपायरी. अचूक निर्णय.",
        "hero_sub": "मराठी, हिंदी आणि इंग्रजी व्हॉइस कमांडद्वारे दुकान व्यवस्थापित करा, एक्सपायरी टाळा आणि दररोज सकाळी ८ वाजता WhatsApp रिपोर्ट मिळवा.",
        "kpi_batches": "एकूण बॅचेस",
        "kpi_at_risk": "धोक्यातील माल",
        "kpi_critical": "अति-तातडीचे (Critical)",
        "kpi_val_risk": "धोक्यातील मालाची किंमत",
        "kpi_profit": "आजचा Gross Profit",
        "voice_btn": "DEME व्हॉइस AI",
        "lang_label": "मराठी"
    },
    "hi": {
        "nav_dashboard": "डैशबोर्ड (Dashboard)",
        "nav_inventory": "इन्वेंटरी (Inventory)",
        "nav_pos": "बिक्री / POS काउंटर",
        "nav_alerts": "एक्सपायरी अलर्ट्स",
        "nav_discounts": "डिस्काउंट सुझाव",
        "nav_assistant": "AI बिज़नेस असिस्टेंट",
        "nav_whatsapp": "WhatsApp रिपोर्ट्स",
        "nav_reports": "रिपोर्ट्स और Excel",
        "nav_settings": "सेटिंग्स और प्रोफाइल",
        "hero_title": "स्मार्ट इन्वेंटरी। कम एक्सपायरी। बेहतर फैसले।",
        "hero_sub": "हिंदी, मराठी और अंग्रेजी वॉइस कमांड से अपनी दुकान संभालें, एक्सपायरी रोकें और रोज सुबह 8 बजे WhatsApp रिपोर्ट पाएं।",
        "kpi_batches": "कुल बैच",
        "kpi_at_risk": "जोखिम में स्टॉक",
        "kpi_critical": "अति-गंभीर (Critical)",
        "kpi_val_risk": "जोखिम वाले स्टॉक का मूल्य",
        "kpi_profit": "आज का Gross Profit",
        "voice_btn": "DEME वॉइस AI",
        "lang_label": "हिंदी"
    }
}


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_globals():
    lang = session.get("lang", "mr")
    t = UI_TRANSLATIONS.get(lang, UI_TRANSLATIONS["en"])
    user = None
    alert_count = 0
    if "user_id" in session:
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        if user:
            lang = user["preferred_language"]
            session["lang"] = lang
            t = UI_TRANSLATIONS.get(lang, UI_TRANSLATIONS["en"])
            batches = compute_batch_analytics(conn, user["id"])
            alert_count = sum(1 for b in batches if b["status"] in ("Expired", "Critical"))
        conn.close()
    return dict(current_user=user, lang=lang, t=t, alert_count=alert_count)


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        chosen_lang = request.form.get("preferred_language", "")

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            ensure_user_settings(conn, user["id"])
            if chosen_lang in ("en", "mr", "hi"):
                conn.execute("UPDATE users SET preferred_language = ? WHERE id = ?", (chosen_lang, user["id"]))
                conn.commit()
                session["lang"] = chosen_lang
            else:
                session["lang"] = user["preferred_language"]
            session["user_id"] = user["id"]
            conn.close()
            flash(f"Welcome back, {user['full_name']} ({user['shop_name']})!", "success")
            return redirect(url_for("dashboard"))
        conn.close()
        flash("Invalid email or password.", "danger")

    return render_template("login.html")


@app.route("/register", methods=["POST"])
def register():
    full_name = request.form.get("full_name", "").strip()
    shop_name = request.form.get("shop_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    mobile_number = request.form.get("mobile_number", "").strip()
    password = request.form.get("password", "")
    preferred_language = request.form.get("preferred_language", "mr")
    whatsapp_opt_in = 1 if request.form.get("whatsapp_opt_in") else 0
    preload_demo = bool(request.form.get("preload_demo"))

    if not all([full_name, shop_name, email, mobile_number, password]):
        flash("All registration fields are required.", "danger")
        return redirect(url_for("login"))

    conn = get_db()
    try:
        now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute("""
            INSERT INTO users (full_name, shop_name, email, mobile_number, password_hash, preferred_language, whatsapp_opt_in, daily_report_time, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, '08:00', ?)
        """, (full_name, shop_name, email, mobile_number, generate_password_hash(password), preferred_language, whatsapp_opt_in, now_ts))
        new_uid = cur.lastrowid
        ensure_user_settings(conn, new_uid)
        if preload_demo:
            seed_sample_bazar_for_user(conn, new_uid)
        conn.commit()
        session["user_id"] = new_uid
        session["lang"] = preferred_language
        flash(f"New Store Profile created for {shop_name} ({email})! Language: {preferred_language.upper()}.", "success")
        return redirect(url_for("dashboard"))
    except Exception:
        flash("Email already registered. Please sign in with your Gmail.", "danger")
        return redirect(url_for("login"))
    finally:
        conn.close()


@app.route("/load-sample-bazar", methods=["POST"])
@login_required
def load_sample_bazar():
    conn = get_db()
    uid = session["user_id"]
    existing = conn.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (uid,)).fetchone()[0]
    if existing == 0:
        seed_sample_bazar_for_user(conn, uid)
        flash("Sample Kirana & Supermarket inventory loaded into your store profile!", "success")
    else:
        flash("Your store already contains active inventory items.", "success")
    conn.close()
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/set-language/<lang_code>", methods=["POST", "GET"])
def set_language(lang_code):
    if lang_code in ("en", "mr", "hi"):
        session["lang"] = lang_code
        if "user_id" in session:
            conn = get_db()
            conn.execute("UPDATE users SET preferred_language = ? WHERE id = ?", (lang_code, session["user_id"]))
            conn.commit()
            conn.close()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"ok": True, "lang": lang_code})
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_db()
    uid = session["user_id"]
    batches = compute_batch_analytics(conn, uid)
    recs = generate_discount_recommendations(conn, uid)
    today_iso = datetime.date.today().isoformat()

    total_batches = len(batches)
    critical_count = sum(1 for b in batches if b["status"] in ("Expired", "Critical"))
    warning_count = sum(1 for b in batches if b["status"] == "Warning")
    safe_count = sum(1 for b in batches if b["status"] in ("Upcoming", "Safe"))
    at_risk_count = critical_count + warning_count
    value_at_risk = round(sum(b["value_at_risk"] for b in batches), 2)

    sales_today = conn.execute("""
        SELECT COALESCE(SUM(total_amount), 0) AS rev,
               COALESCE(SUM(gross_profit), 0) AS gp
        FROM sales WHERE user_id = ? AND date(sold_at) = date(?)
    """, (uid, today_iso)).fetchone()

    insights = []
    if total_batches == 0:
        insights.append("Welcome to your fresh store workspace! Use the floating microphone button to speak your first product batch or load sample kirana data.")
    else:
        dairy_risk = [b for b in batches if "Dairy" in b["category"] and b["status"] in ("Critical", "Warning")]
        if dairy_risk:
            insights.append(f"Dairy & perishable batches ({', '.join(b['product_name'] for b in dairy_risk)}) show elevated expiry risk because current velocity is trailing clearance pace.")
        fast_movers = [b for b in batches if b["daily_velocity"] >= 2.0 and b["status"] == "Safe"]
        if fast_movers:
            insights.append(f"{fast_movers[0]['product_name']} is moving rapidly ({fast_movers[0]['daily_velocity']} units/day). No markdown required.")
        if critical_count > 0:
            insights.append(f"Prioritize {critical_count} critical/expired batches immediately; applying margin-guarded discounts can recover ₹{value_at_risk} in cost value.")

    conn.close()
    return render_template(
        "dashboard.html",
        batches=batches,
        recs=recs[:5],
        total_batches=total_batches,
        at_risk_count=at_risk_count,
        critical_count=critical_count,
        warning_count=warning_count,
        safe_count=safe_count,
        value_at_risk=value_at_risk,
        today_revenue=round(sales_today["rev"], 2),
        today_profit=round(sales_today["gp"], 2),
        insights=insights
    )


@app.route("/inventory", methods=["GET", "POST"])
@login_required
def inventory():
    conn = get_db()
    uid = session["user_id"]
    if request.method == "POST":
        action = request.form.get("action")
        now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if action == "add_product":
            name = request.form.get("name", "").strip()
            brand = request.form.get("brand", "").strip()
            category = request.form.get("category", "Groceries").strip()
            supplier = request.form.get("supplier", "").strip()
            if name:
                conn.execute(
                    "INSERT INTO products (user_id, name, brand, category, supplier, aliases, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (uid, name, brand, category, supplier, name.lower(), now_ts)
                )
                conn.commit()
                flash(f"Product '{name}' saved to your bazar.", "success")
        elif action == "add_batch":
            product_id = int(request.form.get("product_id"))
            batch_code = request.form.get("batch_code", "").strip().upper()
            quantity = int(request.form.get("quantity", 1))
            cost_price = float(request.form.get("cost_price", 0))
            selling_price = float(request.form.get("selling_price", 0))
            mfg_date = request.form.get("mfg_date")
            received_date = request.form.get("received_date") or datetime.date.today().isoformat()
            expiry_date = request.form.get("expiry_date")

            if expiry_date < mfg_date:
                flash("Validation Error: Expiry date cannot be earlier than manufacturing date.", "danger")
            else:
                try:
                    conn.execute("""
                        INSERT INTO batches (user_id, batch_code, product_id, quantity, cost_price, selling_price, mfg_date, received_date, expiry_date, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (uid, batch_code, product_id, quantity, cost_price, selling_price, mfg_date, received_date, expiry_date, now_ts))
                    conn.commit()
                    flash(f"Batch {batch_code} saved to your store inventory.", "success")
                except Exception as e:
                    flash(f"Error adding batch: {e}", "danger")
        return redirect(url_for("inventory"))

    q = request.args.get("q", "").strip().lower()
    cat_filter = request.args.get("category", "")
    risk_filter = request.args.get("risk", "")

    batches = compute_batch_analytics(conn, uid)
    if q:
        batches = [b for b in batches if q in b["product_name"].lower() or q in b["batch_code"].lower() or q in b["brand"].lower()]
    if cat_filter:
        batches = [b for b in batches if b["category"] == cat_filter]
    if risk_filter:
        batches = [b for b in batches if b["status"] == risk_filter]

    products = conn.execute("SELECT * FROM products WHERE user_id = ? ORDER BY name ASC", (uid,)).fetchall()
    categories = sorted({p["category"] for p in products})
    conn.close()
    return render_template("inventory.html", batches=batches, products=products, categories=categories, q=q, cat_filter=cat_filter, risk_filter=risk_filter)


@app.route("/inventory/delete/<int:batch_id>", methods=["POST"])
@login_required
def delete_batch(batch_id):
    conn = get_db()
    conn.execute("DELETE FROM batches WHERE id = ? AND user_id = ?", (batch_id, session["user_id"]))
    conn.commit()
    conn.close()
    flash("Batch deleted safely.", "success")
    return redirect(url_for("inventory"))


@app.route("/sales", methods=["GET", "POST"])
@login_required
def sales():
    conn = get_db()
    uid = session["user_id"]
    if request.method == "POST":
        batch_id = request.form.get("batch_id")
        qty = int(request.form.get("qty", 1))
        token = request.form.get("request_token")
        res = execute_fefo_sale(conn, user_id=uid, batch_id=int(batch_id), qty_to_sell=qty, request_token=token, source="POS")
        if res.get("ok"):
            flash(f"POS Sale Confirmed: {res['qty_sold']} units sold for ₹{res['total_revenue']} (Gross Profit: ₹{res['gross_profit']}).", "success")
        else:
            flash(res.get("error", "Sale blocked."), "danger")
        conn.close()
        return redirect(url_for("sales"))

    batches = compute_batch_analytics(conn, uid)
    sales_rows = conn.execute("""
        SELECT s.*, b.batch_code, p.name AS product_name
        FROM sales s
        JOIN batches b ON s.batch_id = b.id
        JOIN products p ON s.product_id = p.id
        WHERE s.user_id = ?
        ORDER BY s.sold_at DESC, s.id DESC
    """, (uid,)).fetchall()

    total_units = sum(s["qty_sold"] for s in sales_rows)
    total_rev = round(sum(s["total_amount"] for s in sales_rows), 2)
    conn.close()
    return render_template("sales.html", batches=batches, sales_rows=sales_rows, total_units=total_units, total_rev=total_rev)


@app.route("/expiry-alerts")
@login_required
def expiry_alerts():
    conn = get_db()
    batches = compute_batch_analytics(conn, session["user_id"])
    critical_batches = [b for b in batches if b["status"] in ("Expired", "Critical")]
    warning_batches = [b for b in batches if b["status"] == "Warning"]
    upcoming_batches = [b for b in batches if b["status"] == "Upcoming"]
    conn.close()
    return render_template("expiry_alerts.html", critical_batches=critical_batches, warning_batches=warning_batches, upcoming_batches=upcoming_batches)


@app.route("/discount-recommendations")
@login_required
def discount_recommendations():
    conn = get_db()
    uid = session["user_id"]
    recs = generate_discount_recommendations(conn, uid)
    events = conn.execute("""
        SELECT e.*, b.batch_code, p.name AS product_name
        FROM recommendation_events e
        JOIN batches b ON e.batch_id = b.id
        JOIN products p ON b.product_id = p.id
        WHERE e.user_id = ?
        ORDER BY e.id DESC LIMIT 15
    """, (uid,)).fetchall()
    conn.close()
    return render_template("discounts.html", recs=recs, events=events)


@app.route("/discount-recommendations/approve/<int:batch_id>", methods=["POST"])
@login_required
def approve_discount_route(batch_id):
    conn = get_db()
    uid = session["user_id"]
    user = conn.execute("SELECT full_name FROM users WHERE id = ?", (uid,)).fetchone()
    custom_price = request.form.get("custom_price")
    res = apply_discount_approval(
        conn,
        uid,
        batch_id,
        custom_price=float(custom_price) if custom_price else None,
        acted_by=user["full_name"] if user else "Manager"
    )
    conn.close()
    if res.get("ok"):
        flash(f"Markdown Approved for {res['product_name']} ({res['batch_code']}): New Price ₹{res['new_price']} (Margin +₹{res['margin_preserved']}).", "success")
    else:
        flash(res.get("error", "Could not approve discount."), "danger")
    return redirect(url_for("discount_recommendations"))


@app.route("/ai-assistant")
@login_required
def ai_assistant():
    conn = get_db()
    logs = conn.execute("SELECT * FROM voice_audit_logs WHERE user_id = ? ORDER BY id DESC LIMIT 20", (session["user_id"],)).fetchall()
    conn.close()
    return render_template("assistant.html", logs=logs)


@app.route("/whatsapp-reports", methods=["GET", "POST"])
@login_required
def whatsapp_reports():
    conn = get_db()
    uid = session["user_id"]
    if request.method == "POST":
        res = send_whatsapp_business_summary(conn, user_id=uid, message_type="MANUAL_TRIGGER")
        if res.get("ok"):
            flash(f"WhatsApp Business Intelligence Report sent to {res['recipient']} ({res['status']}).", "success")
        else:
            flash(res.get("error", "Failed to send WhatsApp message."), "danger")
        conn.close()
        return redirect(url_for("whatsapp_reports"))

    logs = conn.execute("SELECT * FROM whatsapp_logs WHERE user_id = ? ORDER BY id DESC LIMIT 25", (uid,)).fetchall()
    conn.close()
    return render_template("whatsapp.html", logs=logs)


@app.route("/reports")
@login_required
def reports():
    return render_template("reports.html")


@app.route("/export/xlsx")
@login_required
def export_xlsx():
    conn = get_db()
    buf = generate_excel_workbook(conn, session["user_id"])
    conn.close()
    fname = f"DEME_Inventory_Master_Audit_{datetime.date.today().isoformat()}.xlsx"
    return send_file(buf, as_attachment=True, download_name=fname, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/export/inventory-csv")
@login_required
def export_inventory_csv():
    conn = get_db()
    csv_data = generate_inventory_csv(conn, session["user_id"])
    conn.close()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=DEME_Inventory_Register_{datetime.date.today().isoformat()}.csv"}
    )


@app.route("/export/sales-csv")
@login_required
def export_sales_csv():
    conn = get_db()
    csv_data = generate_sales_csv(conn, session["user_id"])
    conn.close()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=DEME_POS_Sales_Ledger_{datetime.date.today().isoformat()}.csv"}
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    conn = get_db()
    uid = session["user_id"]
    ensure_user_settings(conn, uid)
    if request.method == "POST":
        shop_name = request.form.get("shop_name", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        mobile_number = request.form.get("mobile_number", "").strip()
        preferred_language = request.form.get("preferred_language", "mr")
        whatsapp_opt_in = 1 if request.form.get("whatsapp_opt_in") else 0
        daily_report_time = request.form.get("daily_report_time", "08:00")
        new_password = request.form.get("new_password", "").strip()

        critical_days = int(request.form.get("critical_days", 2))
        warning_days = int(request.form.get("warning_days", 15))
        velocity_window_days = int(request.form.get("velocity_window_days", 30))

        conn.execute("""
            UPDATE users SET shop_name=?, full_name=?, email=?, mobile_number=?, preferred_language=?, whatsapp_opt_in=?, daily_report_time=?
            WHERE id=?
        """, (shop_name, full_name, email, mobile_number, preferred_language, whatsapp_opt_in, daily_report_time, uid))

        if new_password:
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new_password), uid))

        conn.execute("""
            UPDATE settings SET critical_days=?, warning_days=?, velocity_window_days=?, daily_whatsapp_time=? WHERE user_id=?
        """, (critical_days, warning_days, velocity_window_days, daily_report_time, uid))
        conn.commit()
        session["lang"] = preferred_language
        flash("Store configuration, language preference, and WhatsApp schedule updated!", "success")
        conn.close()
        return redirect(url_for("settings"))

    sys_settings = conn.execute("SELECT * FROM settings WHERE user_id = ?", (uid,)).fetchone()
    conn.close()
    return render_template("settings.html", sys_settings=sys_settings)


@app.route("/api/voice/parse", methods=["POST"])
@login_required
def api_voice_parse():
    data = request.get_json(force=True)
    transcript = data.get("transcript", "").strip()
    lang = data.get("language") or session.get("lang", "mr")
    confidence = float(data.get("confidence", 0.95))

    if not transcript:
        return jsonify({"ok": False, "error": "Empty speech input."})

    conn = get_db()
    res = parse_voice_command(conn, session["user_id"], transcript, language=lang, confidence=confidence)
    conn.close()
    return jsonify(res)


@app.route("/api/voice/confirm", methods=["POST"])
@login_required
def api_voice_confirm():
    data = request.get_json(force=True)
    intent = data.get("intent")
    extracted = data.get("extracted", {})
    lang = data.get("language") or session.get("lang", "mr")
    transcript = data.get("transcript", "")

    conn = get_db()
    uid = session["user_id"]
    user = conn.execute("SELECT full_name FROM users WHERE id = ?", (uid,)).fetchone()
    res = execute_voice_action(conn, uid, intent, extracted, language=lang, transcript=transcript, acted_by=user["full_name"] if user else "Shopkeeper")
    conn.close()
    return jsonify(res)


@app.route("/api/voice/undo-last", methods=["POST"])
@login_required
def api_voice_undo():
    conn = get_db()
    uid = session["user_id"]
    last = conn.execute("SELECT * FROM voice_audit_logs WHERE user_id = ? AND undo_payload != '' AND undo_payload != '{}' ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    if not last:
        conn.close()
        return jsonify({"ok": False, "error": "No undoable voice action found."})
    payload = json.loads(last["undo_payload"])
    if payload.get("type") == "DELETE_BATCH":
        conn.execute("DELETE FROM batches WHERE id = ? AND user_id = ?", (payload["batch_id"], uid))
        conn.execute("UPDATE voice_audit_logs SET execution_status = 'UNDONE', undo_payload = '{}' WHERE id = ?", (last["id"],))
        conn.commit()
        conn.close()
        return jsonify({"ok": True, "message": "Last voice batch entry was undone safely."})
    conn.close()
    return jsonify({"ok": False, "error": "Action cannot be automatically undone."})


@app.route("/api/search")
@login_required
def api_search():
    q = request.args.get("q", "").strip().lower()
    conn = get_db()
    batches = compute_batch_analytics(conn, session["user_id"])
    conn.close()
    if not q:
        return jsonify(batches[:6])
    matched = [b for b in batches if q in b["product_name"].lower() or q in b["batch_code"].lower() or q in b["category"].lower()]
    return jsonify(matched[:10])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
