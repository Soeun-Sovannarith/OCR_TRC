"""Review screen: drop in invoices, check the extracted values, download Excel.

Run with:  .venv/bin/streamlit run app.py
"""
import hashlib

import pandas as pd
import streamlit as st

from invoice_reader.export import to_excel
from invoice_reader.loaders import read_file
from invoice_reader.parser import LineItem, check

st.set_page_config(page_title="Invoice Reader", layout="wide")
st.title("Invoice Reader")
st.caption("Reads Khmer invoices (Word, PDF or scan) on this computer. Nothing is sent to the internet.")

files = st.file_uploader(
    "Add invoice files", type=["docx", "pdf", "jpg", "jpeg", "png", "tif", "tiff"],
    accept_multiple_files=True,
)
if not files:
    st.info("Add one or more invoices to begin.")
    st.stop()


@st.cache_data(show_spinner="Reading document…")
def load(name: str, data: bytes, force_ocr: bool):
    return read_file(name, data, force_ocr)


reviewed = []
for f in files:
    data = f.getvalue()
    # Name and content together, so two different pictures never share state
    # and the same picture added twice is still handled.
    key = f"{f.file_id}-{hashlib.md5(data).hexdigest()[:10]}"
    with st.expander(f.name, expanded=True):
        force_ocr = f.name.lower().endswith(".pdf") and st.checkbox(
            "Text looks garbled: read this PDF as a scan instead", key=f"ocr-{key}")
        try:
            result = load(f.name, data, force_ocr)
        except Exception as error:  # a bad file should not stop the others
            st.error(f"Could not read this file: {error}")
            continue
        inv = result.invoice
        left, right = st.columns(2)
        with left:
            st.caption(f"Read as: {result.method}")
            if result.preview is not None:
                st.image(result.preview, width="stretch")
            else:
                st.text_area("Text found in the document", result.text, height=600, key=f"text-{key}")
        with right:
            a, b = st.columns(2)
            inv.invoice_no = a.text_input("Invoice number", inv.invoice_no, key=f"no-{key}")
            inv.invoice_date = b.date_input("Invoice date", inv.invoice_date, format="DD/MM/YYYY", key=f"date-{key}")
            inv.customer = st.text_input("Customer", inv.customer, key=f"cust-{key}")
            st.write("Line items")
            table = st.data_editor(
                pd.DataFrame(
                    [vars(i) for i in inv.items],
                    columns=["code", "description", "quantity", "unit_price", "amount"],
                ).astype({"code": "string", "description": "string",
                          "quantity": "float", "unit_price": "float", "amount": "float"}),
                column_config={
                    "code": "Code", "description": st.column_config.TextColumn("Description", width="large"),
                    "quantity": st.column_config.NumberColumn("Qty"),
                    "unit_price": st.column_config.NumberColumn("Unit price", format="%.2f"),
                    "amount": st.column_config.NumberColumn("Amount", format="%.2f"),
                },
                num_rows="dynamic", hide_index=True, width="stretch", key=f"items-{key}",
            )
            inv.items = [
                LineItem(
                    code=row.code if pd.notna(row.code) else "",
                    description=row.description if pd.notna(row.description) else "",
                    quantity=None if pd.isna(row.quantity) else float(row.quantity),
                    unit_price=None if pd.isna(row.unit_price) else float(row.unit_price),
                    amount=None if pd.isna(row.amount) else float(row.amount),
                )
                for row in table.itertuples()
            ]
            c, d = st.columns(2)
            inv.total_usd = c.number_input("Total (USD)", value=inv.total_usd, format="%.2f", key=f"usd-{key}")
            inv.total_khr = d.number_input("Total (riel)", value=inv.total_khr, format="%.0f", key=f"khr-{key}")

            reading_notes = [w for w in inv.warnings if "OCR" in w or "passes" in w]
            for warning in reading_notes + check(inv):
                st.warning(warning)
            if st.checkbox("I have checked this invoice", key=f"ok-{key}"):
                reviewed.append((f.name, inv))

st.divider()
if reviewed:
    numbers = [inv.invoice_no for _, inv in reviewed if inv.invoice_no]
    repeated = sorted({n for n in numbers if numbers.count(n) > 1})
    if repeated:
        st.warning(f"Invoice number appears more than once: {', '.join(repeated)}. "
                   "Untick the duplicate unless both should be in the Excel file.")
    st.download_button(
        f"Download Excel ({len(reviewed)} of {len(files)} invoices checked)",
        to_excel(reviewed), file_name="invoices.xlsx", type="primary",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
else:
    st.info("Tick “I have checked this invoice” on each invoice you want in the Excel file.")
