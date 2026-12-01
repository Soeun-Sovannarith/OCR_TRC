"""Turn the text of a Khmer invoice into structured fields.

Works on plain lines (from OCR or a PDF text layer) and, when available,
on real table cells (from a Word file or a PDF with a detectable table).
"""
from __future__ import annotations

import difflib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

KHMER_DIGITS = str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789")

MONTHS = {
    "មករា": 1, "កុម្ភៈ": 2, "មីនា": 3, "មេសា": 4, "ឧសភា": 5, "មិថុនា": 6,
    "កក្កដា": 7, "សីហា": 8, "កញ្ញា": 9, "តុលា": 10, "វិច្ឆិកា": 11, "ធ្នូ": 12,
}

COLON = r"[:៖ៈ!]"
KH = r"ក-៿"
MONEY = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{2}(?!\d)"
NUMBER = r"\d[\d.,]*\d|\d"
DATE = rf"ថ្ង[^\s\d]{{0,3}}\s*(\d{{1,2}})\s*ខែ\s*([{KH}]+?)\s*ឆ្ន[^\s\d]{{0,3}}\s*(\d{{4}})"
CODE = r"[A-Z][A-Z0-9-]{0,7}"


@dataclass
class LineItem:
    code: str = ""
    description: str = ""
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


@dataclass
class Invoice:
    invoice_no: str = ""
    invoice_date: date | None = None
    customer: str = ""
    address: str = ""
    phone: str = ""
    seller_tax_id: str = ""
    items: list[LineItem] = field(default_factory=list)
    total_usd: float | None = None
    total_khr: float | None = None
    amount_in_words: str = ""
    warnings: list[str] = field(default_factory=list)


def norm(text: str) -> str:
    """Khmer digits to 0-9 (same length, so positions still line up)."""
    return text.translate(KHMER_DIGITS)


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("​", "")).strip(" |\t")


def parse_amount(text: str) -> float | None:
    """'8.332,83' and '8,332.83' both become 8332.83; '34.031.300' becomes 34031300."""
    s = re.sub(r"[^\d.,]", "", norm(text))
    if not re.search(r"\d", s):
        return None
    last = max(s.rfind("."), s.rfind(","))
    if last == -1:
        return float(s)
    whole, frac = s[:last], s[last + 1:]
    whole = re.sub(r"[.,]", "", whole)
    if len(frac) == 3:  # the last separator groups thousands
        return float(whole + frac)
    return float(f"{whole or '0'}.{frac or '0'}")


def parse_date(text: str) -> date | None:
    m = re.search(DATE, norm(text))
    if not m:
        return None
    day, month_name, year = int(m.group(1)), m.group(2), int(m.group(3))
    month = MONTHS.get(month_name)
    if month is None:  # OCR often gets one letter of the month wrong
        close = difflib.get_close_matches(month_name, MONTHS, n=1, cutoff=0.5)
        month = MONTHS[close[0]] if close else None
    try:
        return date(year, month, day) if month else None
    except ValueError:
        return None


def _is_table_header(line: str) -> bool:
    return "បរិយាយ" in line or ("បរិមាណ" in line and "សរុប" in line)


def _join_khmer(parts: list[str]) -> str:
    out = ""
    for part in parts:
        part = clean(part)
        if not part:
            continue
        khmer_join = out and re.match(rf"[{KH}]", out[-1]) and re.match(rf"[{KH}]", part[0])
        out += part if (not out or khmer_join) else " " + part
    return out


def _items_from_table(table: list[list[str]]) -> list[LineItem] | None:
    header_at = next((i for i, row in enumerate(table) if any(_is_table_header(c) for c in row)), None)
    if header_at is None:
        return None
    cols: dict[str, int] = {}
    for i, cell in enumerate(table[header_at]):
        for key, name in (("កូដ", "code"), ("បរិយាយ", "description"), ("បរិមាណ", "quantity"),
                          ("ឯកតា", "unit_price"), ("សរុប", "amount")):
            if key in cell and name not in cols:
                cols[name] = i
    items = []
    for row in table[header_at + 1:]:
        cells = [clean(c or "") for c in row]
        filled = [c for c in cells if c]
        if not filled:
            continue
        if filled[0].startswith(("សរុប", "ជាអក្សរ")) or len(cells) < len(table[header_at]):
            break

        def get(name: str) -> str:
            i = cols.get(name)
            return cells[i] if i is not None and i < len(cells) else ""

        items.append(LineItem(
            code=get("code"),
            description=get("description"),
            quantity=parse_amount(get("quantity")),
            unit_price=parse_amount(get("unit_price")),
            amount=parse_amount(get("amount")),
        ))
    return items


def _items_from_lines(lines: list[str]) -> list[LineItem]:
    """No real table: each line holding money values anchors one item, and the
    surrounding text lines are attached to the nearest anchor."""
    anchors: list[tuple[int, LineItem]] = []
    rest: list[tuple[int, str]] = []
    for i, raw in enumerate(lines):
        line = norm(raw)
        money = list(re.finditer(MONEY, line))
        if not money:
            rest.append((i, raw))
            continue
        item = LineItem(unit_price=parse_amount(money[0].group()), amount=parse_amount(money[-1].group()))
        before = line[:money[0].start()]
        qty = re.search(r"(?<![\d" + KH + r"])(\d{1,4})\s*[|.'\s]*$", before)
        if qty:
            item.quantity = float(qty.group(1))
            before = before[:qty.start()]
        anchors.append((i, item))
        rest.append((i, raw[:len(before)]))
    if not anchors:
        return []
    texts: dict[int, list[str]] = {i: [] for i, _ in anchors}
    for i, raw in rest:
        nearest = min(anchors, key=lambda a: abs(a[0] - i))
        text = clean(re.sub(r"[|'\"”“]", " ", raw)).strip(" .,:")
        code = re.match(rf"({CODE})(?![A-Za-z])[\s.,|]*", text)
        if code and not nearest[1].code:
            nearest[1].code = code.group(1)
            text = text[code.end():]
        texts[nearest[0]].append(text)
    for i, item in anchors:
        item.description = _join_khmer(texts[i])
    return [item for _, item in anchors]


def parse_invoice(lines: list[str], tables: list[list[list[str]]] | None = None) -> Invoice:
    lines = [clean(l) for l in lines]
    lines = [l for l in lines if l]
    inv = Invoice()

    header_at = next((i for i, l in enumerate(lines) if _is_table_header(l)), None)
    totals_at = next((i for i, l in enumerate(lines) if l.startswith("សរុប") and i > (header_at or 0)), len(lines))
    head = lines[:header_at if header_at is not None else totals_at]

    last_head = -1  # last line that held a header field
    for i, raw in enumerate(head):
        line = norm(raw)
        if re.search(rf"[A-Z]\d{{3}}-\d{{6,}}|ជូន|អាសយដ្ឋាន|ទូរស័ព្ទ|(?<![{KH}])លេខ\s*{COLON}?\s*\d{{3,}}", line) \
                or (parse_date(line) and not re.search(MONEY, line)):
            last_head = i
        if not inv.seller_tax_id and (m := re.search(r"[A-Z]\d{3}-\d{6,}", line)):
            inv.seller_tax_id = m.group()
        if not inv.invoice_no and (m := re.search(rf"(?<![{KH}])លេខ\s*{COLON}?\s*(\d{{3,}})", line)):
            inv.invoice_no = m.group(1)
        if inv.invoice_date is None:
            inv.invoice_date = parse_date(line)
        if not inv.customer and (m := re.search(rf"ជូន\s*{COLON}?\s*(.+)", raw)):
            inv.customer = clean(re.split(rf"\s+\S*\s*{COLON}?\s*[\d០-៩]{{4,}}\s*\S*$", m.group(1))[0])
        if not inv.phone and (m := re.search(rf"ទូរស័ព្ទ\S*\s*{COLON}?\s*([\d ]{{6,}})", line)):
            inv.phone = clean(m.group(1))
        if not inv.address and "អាសយដ្ឋាន" in raw:
            parts = [raw.split("អាសយដ្ឋាន", 1)[1]]
            for nxt in head[i + 1:]:
                if re.search(r"ទូរស័ព្ទ|ជូន", nxt) or parse_date(nxt) and len(nxt) < 40:
                    break
                parts.append(nxt)
            text = " ".join(parts)
            m = re.search(DATE, norm(text))  # the date sits beside the address and can leak in
            if m:
                text = text[:m.start()] + text[m.end():]
            inv.address = clean(text).lstrip(":៖ៈ ").rstrip(" i|")

    for raw in lines:
        line = norm(raw)
        if "សរុប" in raw and "ដុល្ល" in raw and inv.total_usd is None:
            if m := re.findall(MONEY, line.split("ដុល្ល", 1)[1]):
                inv.total_usd = parse_amount(m[-1])
        elif "សរុប" in raw and "រៀល" in raw and inv.total_khr is None:
            if m := re.findall(NUMBER, line.split("រៀល", 1)[1]):
                inv.total_khr = parse_amount(m[-1])
        elif not inv.amount_in_words and (m := re.search(rf"ជាអក្សរ\s*{COLON}?\s*(.+)", raw)):
            inv.amount_in_words = clean(m.group(1))

    for table in tables or []:
        items = _items_from_table(table)
        if items:
            inv.items = items
            break
    if not inv.items:
        # OCR sometimes drops the table's heading row; then the items are
        # whatever sits between the last header field and the totals.
        start = header_at if header_at is not None else last_head
        inv.items = _items_from_lines(lines[start + 1:totals_at])

    inv.warnings = check(inv)
    return inv


def check(inv: Invoice) -> list[str]:
    """Things a person should look at before the data goes into QuickBooks."""
    w = []
    for label, value in (("Invoice number", inv.invoice_no), ("Invoice date", inv.invoice_date),
                         ("Customer", inv.customer), ("Total (USD)", inv.total_usd)):
        if not value:
            w.append(f"{label} was not found.")
    if not inv.items:
        w.append("No line items were found.")
    for n, item in enumerate(inv.items, 1):
        if item.quantity is None:
            w.append(f"Line {n}: quantity was not read.")
        elif item.unit_price is not None and item.amount is not None \
                and abs(item.quantity * item.unit_price - item.amount) > 0.01:
            w.append(f"Line {n}: quantity × unit price does not equal the line amount.")
    amounts = [i.amount for i in inv.items if i.amount is not None]
    if amounts and inv.total_usd is not None and abs(sum(amounts) - inv.total_usd) > 0.01:
        w.append(f"Line amounts add up to {sum(amounts):,.2f} but the USD total says {inv.total_usd:,.2f}.")
    if inv.total_usd and inv.total_khr:
        rate = inv.total_khr / inv.total_usd
        if not 3500 <= rate <= 4500:
            w.append(f"USD and riel totals imply an exchange rate of {rate:,.0f}, which looks wrong.")
    return w


def merge(candidates: list[Invoice]) -> Invoice:
    """Combine several OCR readings of the same page: each field takes the value
    most readings agree on, and disagreements are reported."""
    if len(candidates) == 1:
        return candidates[0]
    out = Invoice()
    notes = []
    labels = {"invoice_no": "Invoice number", "invoice_date": "Invoice date", "customer": "Customer",
              "total_usd": "Total (USD)", "total_khr": "Total (riel)"}
    for name in ("invoice_no", "invoice_date", "customer", "address", "phone", "seller_tax_id",
                 "total_usd", "total_khr", "amount_in_words"):
        values = [getattr(c, name) for c in candidates if getattr(c, name)]
        if not values:
            continue
        best, _ = Counter(values).most_common(1)[0]
        setattr(out, name, best)
        if name in labels and len(set(values)) > 1:
            others = ", ".join(str(v) for v in dict.fromkeys(values) if v != best)
            notes.append(f"{labels[name]} was read differently between passes (also seen: {others}).")

    def completeness(c: Invoice) -> int:
        return sum((bool(i.code) + bool(i.description) + (i.quantity is not None)
                    + (i.unit_price is not None) + (i.amount is not None)) for i in c.items)

    with_items = [c for c in candidates if c.items]
    if with_items:
        best_c = max(with_items, key=completeness)
        out.items = best_c.items
        for n, item in enumerate(out.items):  # fill gaps from the other readings
            for other in with_items:
                if len(other.items) != len(out.items):
                    continue
                o = other.items[n]
                item.code = item.code or o.code
                if item.quantity is None:
                    item.quantity = o.quantity
    out.warnings = notes + check(out)
    return out
