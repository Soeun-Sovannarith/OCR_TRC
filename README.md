# Invoice Reader

Reads Khmer invoices (Word, PDF, or scanned image), shows the extracted values
for checking, and exports one Excel sheet with a row per invoice line.
Runs entirely on this computer; no document is sent anywhere.

## Run

    .venv/bin/streamlit run app.py

Then open http://localhost:8501.

## Set up on another computer

1. Install Python 3.12 and Tesseract OCR (Windows installer: UB Mannheim build).
2. `pip install -r requirements.txt`
3. Keep the `tessdata` folder (Khmer and English OCR models) next to `app.py`.

## Layout

- `invoice_reader/loaders.py`: reads each file type; scans go through OCR.
- `invoice_reader/parser.py`: finds the fields and checks the totals.
- `invoice_reader/export.py`: Excel columns. Change `COLUMNS` to match QuickBooks.
- `samples/fake_invoice.docx`: invented invoice used by the tests.

## Test

    .venv/bin/python -m pytest tests
