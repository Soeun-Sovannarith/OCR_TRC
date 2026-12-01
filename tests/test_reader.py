from datetime import date
from pathlib import Path

from invoice_reader.export import to_excel
from invoice_reader.loaders import read_file
from invoice_reader.parser import parse_amount, parse_date

SAMPLES = Path(__file__).parent.parent / "samples"


def test_amounts():
    assert parse_amount("៨.៣៣២,៨៣") == 8332.83
    assert parse_amount("8,332.83") == 8332.83
    assert parse_amount("៣៤.០៣១.៣០០") == 34031300
    assert parse_amount("១") == 1


def test_date():
    assert parse_date("ថ្ងៃទី២៦ ខែតុលា ឆ្នាំ២០២៦") == date(2026, 10, 26)
    assert parse_date("ថ្ងៃទី២៦ខែកុលាឆ្នាំ២០២៦") == date(2026, 10, 26)  # OCR slip in the month


def test_word_invoice():
    path = SAMPLES / "fake_invoice.docx"
    result = read_file(path.name, path.read_bytes())
    inv = result.invoice
    assert inv.invoice_no == "000123"
    assert inv.invoice_date == date(2026, 11, 5)
    assert inv.customer == "ក្រុមហ៊ុន គំរូ សាកល្បង ឯ.ក"
    assert inv.phone == "023 000 000"
    assert [(i.code, i.quantity, i.unit_price, i.amount) for i in inv.items] == [
        ("RS", 1, 1250.5, 1250.5), ("LF", 2, 300, 600)]
    assert inv.total_usd == 1850.5
    assert inv.total_khr == 7557400
    assert inv.warnings == []
    assert to_excel([(path.name, inv)])[:2] == b"PK"
