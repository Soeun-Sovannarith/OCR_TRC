"""Write reviewed invoices to one Excel sheet, one row per invoice line."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .parser import Invoice

# Reorder or rename these once the QuickBooks entry screen's columns are known.
COLUMNS = [
    "Invoice No", "Date", "Customer", "Item Code", "Description",
    "Qty", "Unit Price", "Amount", "Total USD", "Total KHR", "Source File",
]


def to_excel(invoices: list[tuple[str, Invoice]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for source, inv in invoices:
        for item in inv.items or [None]:
            ws.append([
                inv.invoice_no, inv.invoice_date, inv.customer,
                item.code if item else "", item.description if item else "",
                item.quantity if item else None, item.unit_price if item else None,
                item.amount if item else None, inv.total_usd, inv.total_khr, source,
            ])
    for row in ws.iter_rows(min_row=2):
        row[0].number_format = "@"  # keep leading zeros in invoice numbers
        row[1].number_format = "DD/MM/YYYY"
        for i in (6, 7, 8):
            row[i].number_format = "#,##0.00"
        row[9].number_format = "#,##0"
    for i, width in enumerate([14, 12, 32, 10, 60, 8, 14, 14, 14, 16, 30], 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
