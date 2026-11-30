import io
import csv
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule
from engines.prediction_engine import compute_batch_analytics
from engines.discount_engine import generate_discount_recommendations


def generate_excel_workbook(conn, user_id):
    wb = openpyxl.Workbook()
    batches = compute_batch_analytics(conn, user_id)
    recs = generate_discount_recommendations(conn, user_id)
    sales = conn.execute("""
        SELECT s.*, b.batch_code, p.name AS product_name
        FROM sales s
        JOIN batches b ON s.batch_id = b.id
        JOIN products p ON s.product_id = p.id
        WHERE s.user_id = ?
        ORDER BY s.sold_at DESC
    """, (user_id,)).fetchall()

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    total_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    total_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1")
    )

    ws1 = wb.active
    ws1.title = "Inventory Master"
    headers1 = [
        "Batch ID", "Product", "Brand", "Category", "Quantity",
        "Cost Price (₹)", "Selling Price (₹)", "Mfg Date", "Received Date",
        "Expiry Date", "Days Left", "Daily Velocity", "Predicted Unsold",
        "Risk Score (%)", "Status", "Value at Risk (₹)"
    ]
    ws1.append(headers1)
    for col_idx in range(1, len(headers1) + 1):
        c = ws1.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")

    for b in batches:
        ws1.append([
            b["batch_code"], b["product_name"], b["brand"], b["category"], b["quantity"],
            b["cost_price"], b["selling_price"], b["mfg_date"], b["received_date"],
            b["expiry_date"], b["days_left"], b["daily_velocity"], b["predicted_unsold"],
            b["risk_score"], b["status"], b["value_at_risk"]
        ])

    last_row1 = len(batches) + 1
    tot_row1 = last_row1 + 1
    ws1.cell(row=tot_row1, column=1, value="TOTALS")
    ws1.cell(row=tot_row1, column=5, value=f"=SUM(E2:E{last_row1})" if last_row1 >= 2 else 0)
    ws1.cell(row=tot_row1, column=13, value=f"=SUM(M2:M{last_row1})" if last_row1 >= 2 else 0)
    ws1.cell(row=tot_row1, column=16, value=f"=SUM(P2:P{last_row1})" if last_row1 >= 2 else 0)
    for col_idx in range(1, len(headers1) + 1):
        c = ws1.cell(row=tot_row1, column=col_idx)
        c.fill = total_fill
        c.font = total_font
        c.border = thin_border

    red_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    red_font = Font(color="991B1B", bold=True)
    amber_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    amber_font = Font(color="92400E", bold=True)
    green_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    green_font = Font(color="166534", bold=True)

    if last_row1 >= 2:
        ws1.conditional_formatting.add(f"O2:O{last_row1}", CellIsRule(operator="equal", formula=['"Critical"'], fill=red_fill, font=red_font))
        ws1.conditional_formatting.add(f"O2:O{last_row1}", CellIsRule(operator="equal", formula=['"Expired"'], fill=red_fill, font=red_font))
        ws1.conditional_formatting.add(f"O2:O{last_row1}", CellIsRule(operator="equal", formula=['"Warning"'], fill=amber_fill, font=amber_font))
        ws1.conditional_formatting.add(f"O2:O{last_row1}", CellIsRule(operator="equal", formula=['"Safe"'], fill=green_fill, font=green_font))

    ws2 = wb.create_sheet("POS Sales Ledger")
    headers2 = ["Txn ID", "Batch ID", "Product", "Qty Sold", "Unit Price (₹)", "Unit Cost (₹)", "Total Revenue (₹)", "Gross Profit (₹)", "Source", "Timestamp"]
    ws2.append(headers2)
    for col_idx in range(1, len(headers2) + 1):
        c = ws2.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font

    for s in sales:
        ws2.append([
            s["id"], s["batch_code"], s["product_name"], s["qty_sold"],
            s["unit_price"], s["unit_cost"], s["total_amount"], s["gross_profit"],
            s["source"], s["sold_at"]
        ])
    last_row2 = len(sales) + 1
    tot_row2 = last_row2 + 1
    ws2.cell(row=tot_row2, column=1, value="TOTALS")
    ws2.cell(row=tot_row2, column=4, value=f"=SUM(D2:D{last_row2})" if last_row2 >= 2 else 0)
    ws2.cell(row=tot_row2, column=7, value=f"=SUM(G2:G{last_row2})" if last_row2 >= 2 else 0)
    ws2.cell(row=tot_row2, column=8, value=f"=SUM(H2:H{last_row2})" if last_row2 >= 2 else 0)
    for col_idx in range(1, len(headers2) + 1):
        c = ws2.cell(row=tot_row2, column=col_idx)
        c.fill = total_fill
        c.font = total_font

    ws3 = wb.create_sheet("Discount Recommendations")
    headers3 = ["Batch ID", "Product", "Days Left", "Current Price (₹)", "Unit Cost Floor (₹)", "Discount (%)", "Clearance Price (₹)", "Margin Preserved (₹)", "Status"]
    ws3.append(headers3)
    for col_idx in range(1, len(headers3) + 1):
        c = ws3.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font

    for r in recs:
        ws3.append([
            r["batch_code"], r["product_name"], r["days_left"], r["current_price"],
            r["cost_price"], r["effective_discount_pct"], r["new_clearance_price"],
            r["margin_preserved"], "Applied" if r["already_applied"] else "Recommended"
        ])

    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 34)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_inventory_csv(conn, user_id):
    batches = compute_batch_analytics(conn, user_id)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Batch ID", "Product", "Brand", "Category", "Quantity", "Cost Price", "Selling Price", "Mfg Date", "Received Date", "Expiry Date", "Days Left", "Risk Score (%)", "Status", "Value at Risk"])
    for b in batches:
        writer.writerow([
            b["batch_code"], b["product_name"], b["brand"], b["category"], b["quantity"],
            b["cost_price"], b["selling_price"], b["mfg_date"], b["received_date"],
            b["expiry_date"], b["days_left"], b["risk_score"], b["status"], b["value_at_risk"]
        ])
    return out.getvalue()


def generate_sales_csv(conn, user_id):
    sales = conn.execute("""
        SELECT s.*, b.batch_code, p.name AS product_name
        FROM sales s JOIN batches b ON s.batch_id = b.id JOIN products p ON s.product_id = p.id
        WHERE s.user_id = ?
        ORDER BY s.sold_at DESC
    """, (user_id,)).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Txn ID", "Batch ID", "Product", "Qty Sold", "Unit Price", "Unit Cost", "Total Amount", "Gross Profit", "Source", "Timestamp"])
    for s in sales:
        writer.writerow([
            s["id"], s["batch_code"], s["product_name"], s["qty_sold"],
            s["unit_price"], s["unit_cost"], s["total_amount"], s["gross_profit"],
            s["source"], s["sold_at"]
        ])
    return out.getvalue()
