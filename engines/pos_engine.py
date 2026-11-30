import uuid
import datetime


def execute_fefo_sale(conn, user_id, product_id=None, batch_id=None, qty_to_sell=1, request_token=None, source="POS"):
    qty_to_sell = int(qty_to_sell)
    if qty_to_sell <= 0:
        return {"ok": False, "error": "Quantity to sell must be at least 1."}

    if not request_token:
        request_token = f"TXN-{uuid.uuid4().hex[:12].upper()}"

    existing = conn.execute("SELECT id FROM sales WHERE request_token = ?", (request_token,)).fetchone()
    if existing:
        return {"ok": False, "error": "Duplicate transaction blocked by request token guard."}

    today_str = datetime.date.today().isoformat()
    now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if batch_id:
        batch = conn.execute("""
            SELECT b.*, p.name AS product_name
            FROM batches b JOIN products p ON b.product_id = p.id
            WHERE b.id = ? AND b.user_id = ?
        """, (batch_id, user_id)).fetchone()
        if not batch:
            return {"ok": False, "error": "Batch not found in your store."}
        if batch["expiry_date"] <= today_str:
            return {
                "ok": False,
                "locked": True,
                "error": f"POS SAFETY LOCKOUT: Batch {batch['batch_code']} ({batch['product_name']}) has ≤ 0 days shelf life left and is blocked from checkout."
            }
        if batch["quantity"] < qty_to_sell:
            return {"ok": False, "error": f"Insufficient stock in {batch['batch_code']}. Available: {batch['quantity']} units."}
        candidate_batches = [batch]
    elif product_id:
        candidate_batches = conn.execute("""
            SELECT b.*, p.name AS product_name
            FROM batches b JOIN products p ON b.product_id = p.id
            WHERE b.user_id = ? AND b.product_id = ? AND b.quantity > 0 AND b.expiry_date > ?
            ORDER BY b.expiry_date ASC, b.id ASC
        """, (user_id, product_id, today_str)).fetchall()

        if not candidate_batches:
            expired_check = conn.execute(
                "SELECT batch_code FROM batches WHERE user_id = ? AND product_id = ? AND quantity > 0 AND expiry_date <= ?",
                (user_id, product_id, today_str)
            ).fetchone()
            if expired_check:
                return {
                    "ok": False,
                    "locked": True,
                    "error": f"POS SAFETY LOCKOUT: Remaining batch ({expired_check['batch_code']}) is expired/critical (≤ 0 days) and blocked from sale."
                }
            return {"ok": False, "error": "No sellable stock available for this product."}

        total_avail = sum(b["quantity"] for b in candidate_batches)
        if total_avail < qty_to_sell:
            return {"ok": False, "error": f"Insufficient FEFO stock across active batches. Available: {total_avail} units."}
    else:
        return {"ok": False, "error": "Specify either product_id or batch_id."}

    remaining = qty_to_sell
    allocations = []
    total_revenue = 0.0
    total_profit = 0.0

    for idx, b in enumerate(candidate_batches):
        if remaining <= 0:
            break
        deduct = min(b["quantity"], remaining)
        new_qty = b["quantity"] - deduct
        rev = round(deduct * b["selling_price"], 2)
        gp = round(deduct * (b["selling_price"] - b["cost_price"]), 2)
        sub_token = request_token if idx == 0 else f"{request_token}-P{idx}"

        conn.execute("UPDATE batches SET quantity = ? WHERE id = ? AND user_id = ?", (new_qty, b["id"], user_id))
        conn.execute("""
            INSERT INTO sales (user_id, batch_id, product_id, qty_sold, unit_price, unit_cost, total_amount, gross_profit, request_token, sold_at, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, b["id"], b["product_id"], deduct, b["selling_price"], b["cost_price"], rev, gp, sub_token, now_ts, source))

        allocations.append({
            "batch_code": b["batch_code"],
            "product_name": b["product_name"],
            "deducted": deduct,
            "remaining_in_batch": new_qty,
            "unit_price": b["selling_price"],
            "amount": rev
        })
        total_revenue += rev
        total_profit += gp
        remaining -= deduct

    conn.commit()
    return {
        "ok": True,
        "qty_sold": qty_to_sell,
        "total_revenue": round(total_revenue, 2),
        "gross_profit": round(total_profit, 2),
        "allocations": allocations
    }
