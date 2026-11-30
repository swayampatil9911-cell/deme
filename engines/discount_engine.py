import datetime
from engines.prediction_engine import compute_batch_analytics


def generate_discount_recommendations(conn, user_id):
    settings = conn.execute("SELECT * FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    cost_floor_enabled = bool(settings["cost_floor_enabled"]) if settings else True

    batches = compute_batch_analytics(conn, user_id)
    recommendations = []

    for b in batches:
        if b["days_left"] < 0 or b["quantity"] <= 0:
            continue

        if b["days_left"] <= 2 or b["status"] == "Critical":
            target_pct = 20.0
        elif b["days_left"] <= 15 or b["status"] == "Warning":
            target_pct = 15.0
        elif b["days_left"] <= 30 or b["risk_score"] >= 25.0:
            target_pct = 10.0
        else:
            target_pct = 5.0

        raw_discounted_price = round(b["selling_price"] * (1.0 - target_pct / 100.0), 2)
        safe_price = max(b["cost_price"], raw_discounted_price) if cost_floor_enabled else raw_discounted_price
        actual_pct = round(((b["selling_price"] - safe_price) / b["selling_price"]) * 100.0, 1) if b["selling_price"] > 0 else 0.0
        margin_preserved = round(safe_price - b["cost_price"], 2)

        recent_event = conn.execute("""
            SELECT * FROM recommendation_events
            WHERE user_id = ? AND batch_id = ? AND action = 'APPROVED'
            ORDER BY id DESC LIMIT 1
        """, (user_id, b["id"])).fetchone()

        already_applied = bool(recent_event and abs(recent_event["new_price"] - b["selling_price"]) < 0.01)

        recommendations.append({
            "batch_id": b["id"],
            "batch_code": b["batch_code"],
            "product_name": b["product_name"],
            "category": b["category"],
            "quantity": b["quantity"],
            "days_left": b["days_left"],
            "status": b["status"],
            "risk_score": b["risk_score"],
            "current_price": b["selling_price"],
            "cost_price": b["cost_price"],
            "target_discount_pct": target_pct,
            "effective_discount_pct": actual_pct,
            "new_clearance_price": safe_price,
            "margin_preserved": margin_preserved,
            "est_clearance_revenue": round(safe_price * b["quantity"], 2),
            "cost_floor_clamped": safe_price > raw_discounted_price,
            "already_applied": already_applied
        })

    return recommendations


def apply_discount_approval(conn, user_id, batch_id, custom_price=None, acted_by="Store Manager"):
    settings = conn.execute("SELECT * FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    cost_floor_enabled = bool(settings["cost_floor_enabled"]) if settings else True

    recs = generate_discount_recommendations(conn, user_id)
    target = next((r for r in recs if r["batch_id"] == int(batch_id)), None)
    if not target:
        return {"ok": False, "error": "Eligible active batch not found for discounting."}

    new_price = float(custom_price) if custom_price is not None else target["new_clearance_price"]
    if cost_floor_enabled and new_price < target["cost_price"]:
        return {
            "ok": False,
            "error": f"Cost Floor Guardrail: New price ₹{new_price:.2f} cannot be below unit cost ₹{target['cost_price']:.2f}."
        }

    old_price = target["current_price"]
    disc_pct = round(((old_price - new_price) / old_price) * 100.0, 1) if old_price > 0 else 0.0
    now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn.execute("UPDATE batches SET selling_price = ? WHERE id = ? AND user_id = ?", (new_price, batch_id, user_id))
    cur = conn.execute("""
        INSERT INTO recommendations (user_id, batch_id, suggested_discount_pct, suggested_price, estimated_revenue, margin_preserved, status, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'APPROVED', ?)
    """, (user_id, batch_id, disc_pct, new_price, round(new_price * target["quantity"], 2), round(new_price - target["cost_price"], 2), now_ts))
    rec_id = cur.lastrowid

    conn.execute("""
        INSERT INTO recommendation_events (user_id, recommendation_id, batch_id, action, old_price, new_price, discount_pct, acted_by, acted_at)
        VALUES (?, ?, ?, 'APPROVED', ?, ?, ?, ?, ?)
    """, (user_id, rec_id, batch_id, old_price, new_price, disc_pct, acted_by, now_ts))
    conn.commit()

    return {
        "ok": True,
        "batch_code": target["batch_code"],
        "product_name": target["product_name"],
        "old_price": old_price,
        "new_price": new_price,
        "discount_pct": disc_pct,
        "margin_preserved": round(new_price - target["cost_price"], 2)
    }
