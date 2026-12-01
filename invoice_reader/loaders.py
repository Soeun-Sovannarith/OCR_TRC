"""Read a Word file, PDF or image from disk and hand back an Invoice.

Everything runs on this computer: no file or text is sent anywhere.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .parser import Invoice, merge, parse_invoice

TESSDATA = Path(__file__).resolve().parent.parent / "tessdata"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


@dataclass
class Result:
    invoice: Invoice
    method: str  # "Word file", "PDF text", "OCR"
    preview: Image.Image | None  # picture of the page, when there is one
    text: str  # what was read, for the review screen


def _ocr_passes(image: Image.Image) -> list[str]:
    """Several readings of the same page. Each setting misreads different
    fields on low-quality scans, so the parser compares them."""
    import pytesseract

    gray = image.convert("L")
    scale = max(1, round(1800 / gray.width))
    big = gray.resize((gray.width * scale, gray.height * scale), Image.LANCZOS) if scale > 1 else gray
    passes = [(big, 4), (big, 6)]
    if scale > 1:
        passes.append((gray, 4))
    return [
        pytesseract.image_to_string(img, lang="khm+eng", config=f'--tessdata-dir "{TESSDATA}" --psm {psm}')
        for img, psm in passes
    ]


def _from_image(image: Image.Image) -> Result:
    texts = _ocr_passes(image)
    invoice = merge([parse_invoice(t.splitlines()) for t in texts])
    invoice.warnings.insert(0, "Read from a scan by OCR: check every value against the document.")
    return Result(invoice, "OCR", image, texts[0])


def _docx_cell_rows(table) -> list[list[str]]:
    rows = []
    for row in table.rows:
        seen, cells = set(), []
        for cell in row.cells:  # merged cells are repeated; keep each once
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            cells.append(cell.text.replace("\n", " "))
        rows.append(cells)
    return rows


def _from_docx(data: bytes) -> Result:
    import docx
    from docx.table import Table

    doc = docx.Document(io.BytesIO(data))
    lines: list[str] = []
    tables: list[list[list[str]]] = []
    # Text boxes are not part of the normal flow, and headers often live in them.
    for box in doc.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}txbxContent"):
        for p in box.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            lines.append("".join(t.text or "" for t in p.iter(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")))
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            rows = _docx_cell_rows(block)
            tables.append(rows)
            lines.extend("  ".join(c for c in row if c.strip()) for row in rows)
        else:
            lines.extend(block.text.replace("\n", "\t").split("\t"))
    return Result(parse_invoice(lines, tables), "Word file", None, "\n".join(l for l in lines if l.strip()))


def _from_pdf(data: bytes, force_ocr: bool) -> Result:
    import pdfplumber
    import pypdfium2

    page_image = pypdfium2.PdfDocument(data)[0].render(scale=3).to_pil()
    if not force_ocr:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page = pdf.pages[0]
            text = page.extract_text() or ""
            tables = [[[c or "" for c in row] for row in t] for t in page.extract_tables()]
        if len(text.strip()) >= 50:
            return Result(parse_invoice(text.splitlines(), tables), "PDF text", page_image, text)
    return _from_image(page_image)


def read_file(name: str, data: bytes, force_ocr: bool = False) -> Result:
    ext = Path(name).suffix.lower()
    if ext == ".docx":
        return _from_docx(data)
    if ext == ".pdf":
        return _from_pdf(data, force_ocr)
    if ext in IMAGE_TYPES:
        return _from_image(Image.open(io.BytesIO(data)))
    raise ValueError(f"Unsupported file type: {ext or name}. Use .docx, .pdf or an image.")
