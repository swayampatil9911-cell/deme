import datetime


def compute_batch_analytics(conn, user_id):
    settings = conn.execute("SELECT * FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    crit_days = settings["critical_days"] if settings else 2
    warn_days = settings["warning_days"] if settings else 15
    vel_window = settings["velocity_window_days"] if settings else 30
    min_sales_conf = settings["min_sales_for_confidence"] if settings else 2

    today = datetime.date.today()
    window_start = (today - datetime.timedelta(days=vel_window)).isoformat()

    batches = conn.execute("""
        SELECT b.*, p.name AS product_name, p.brand, p.category, p.supplier
        FROM batches b
        JOIN products p ON b.product_id = p.id
        WHERE b.user_id = ?
        ORDER BY b.expiry_date ASC, b.id ASC
    """, (user_id,)).fetchall()

    results = []
    for b in batches:
        exp_date = datetime.date.fromisoformat(b["expiry_date"])
        rec_date = datetime.date.fromisoformat(b["received_date"])
        days_left = (exp_date - today).days
        days_in_store = max(1, (today - rec_date).days)
        effective_window = min(vel_window, days_in_store)

        sales_row = conn.execute("""
            SELECT COALESCE(SUM(qty_sold), 0) AS total_sold, COUNT(*) AS txn_count
            FROM sales
            WHERE user_id = ? AND product_id = ? AND date(sold_at) >= date(?)
        """, (user_id, b["product_id"], window_start)).fetchone()

        total_sold = sales_row["total_sold"] or 0
        txn_count = sales_row["txn_count"] or 0
        daily_velocity = round(total_sold / float(effective_window), 2)
        low_confidence = txn_count < min_sales_conf and total_sold == 0

        if days_left < 0:
            status = "Expired"
            risk_score = 100.0
            predicted_unsold = b["quantity"]
        elif days_left == 0:
            status = "Critical"
            risk_score = 100.0
            predicted_unsold = b["quantity"]
        else:
            expected_sales_before_expiry = daily_velocity * days_left
            predicted_unsold = max(0, round(b["quantity"] - expected_sales_before_expiry))
            unsold_ratio = (predicted_unsold / b["quantity"]) if b["quantity"] > 0 else 0.0

            if days_left <= crit_days:
                status = "Critical"
                risk_score = round(max(85.0, min(100.0, unsold_ratio * 100.0)), 1)
            elif days_left <= warn_days:
                status = "Warning"
                risk_score = round(max(45.0, min(95.0, unsold_ratio * 100.0)), 1)
            elif days_left <= 30:
                status = "Upcoming"
                risk_score = round(max(15.0, min(55.0, unsold_ratio * 80.0)), 1)
            else:
                status = "Safe"
                risk_score = round(min(30.0, unsold_ratio * 50.0), 1)

        value_at_risk = round(predicted_unsold * b["cost_price"], 2) if status in ("Expired", "Critical", "Warning") else 0.0

        results.append({
            "id": b["id"],
            "batch_code": b["batch_code"],
            "product_id": b["product_id"],
            "product_name": b["product_name"],
            "brand": b["brand"] or "",
            "category": b["category"],
            "supplier": b["supplier"] or "",
            "quantity": b["quantity"],
            "cost_price": round(b["cost_price"], 2),
            "selling_price": round(b["selling_price"], 2),
            "mfg_date": b["mfg_date"],
            "received_date": b["received_date"],
            "expiry_date": b["expiry_date"],
            "days_left": days_left,
            "daily_velocity": daily_velocity,
            "predicted_unsold": predicted_unsold,
            "risk_score": risk_score,
            "status": status,
            "low_confidence": low_confidence,
            "confidence_label": "Insufficient data" if low_confidence else "High confidence",
            "value_at_risk": value_at_risk,
            "total_cost_value": round(b["quantity"] * b["cost_price"], 2),
            "total_retail_value": round(b["quantity"] * b["selling_price"], 2),
            "is_pos_locked": days_left <= 0 or b["quantity"] <= 0
        })

    return results
