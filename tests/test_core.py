import io
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import core
from schema import Line, Page

CUSTOMERS = {"C.00001": "TOKO CONTOH", "C.00002": "SATU/DUA FARM"}


def line(name, qty, price, order="kg", priced="kg", weight=None, total=None):
    return Line(name=name, order_qty=qty, order_unit=order, price_unit=priced,
                pack_weight_kg=weight, unit_price=price, line_total=total)


def photo(lines, total, name="a.jpg", number="INV1", company="Toko Contoh", day="2026-11-22"):
    page = Page(is_invoice=True, invoice_number=number, delivery_company=company,
                delivery_date=day, lines=lines, total_price=total, unclear=[])
    return core.Photo(name, page, customer=core.match_customer(company, CUSTOMERS))


def run(photos):
    core.auto_group(photos)
    return core.build_invoices(photos, CUSTOMERS)


def template():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Template"
    ws["A1"], ws["L1"], ws["AW1"] = "Customer No", "Description", "Item No"
    ws["B2"] = "tetap"
    for r in range(2, 40):
        ws[f"AW{r}"] = 101514
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_conversion():
    assert core.quantity(line("x", 6, 1, "box", weight=0.3))[0] == core.dec("1.8")
    assert core.quantity(line("x", 2, 1, "bunch", weight=0.15))[0] == core.dec("0.3")
    assert core.quantity(line("x", 2, 1, "bunch"))[0] is None


def test_customer_match_is_strict():
    assert core.match_customer("Toko  Contoh", CUSTOMERS) == "C.00001"
    assert core.match_customer("Dua Farm", CUSTOMERS) == "C.00002"
    assert core.match_customer("Toko", CUSTOMERS) is None


def test_fill_template_layout():
    one = photo([line("Produk A", 0.4, 10000), line("Produk B", 6, 20000, "box", weight=0.3)], 40000)
    two = photo([line("Produk C", 0.3, 10000)], 3000, "b.jpg", "INV2")
    invoices, errors = run([one, two])
    assert errors == []
    ws = openpyxl.load_workbook(io.BytesIO(core.fill_template(template(), invoices)))["Template"]
    assert ws["A1"].value == "Customer No" and ws["B2"].value == "tetap"
    for r in (2, 5):
        assert [ws[f"{c}{r}"].value for c in ("A", "C", "D", "L")] == [
            "C.00001", core.BRANCH, "22/11/2026", core.DESCRIPTION]
    assert ws["A3"].value is None and ws["L3"].value is None
    assert ws["AX3"].value == 1.8 and ws["BB5"].value == "Produk C"
    assert all(ws[f"{c}4"].value is None for c in core.COLUMNS)
    assert all(ws[f"AW{r}"].value is None for r in range(6, 40))


@pytest.mark.parametrize("bad", [
    {"total": 1}, {"company": "Toko Lain"}, {"day": None},
])
def test_problems_block(bad):
    args = {"lines": [line("A", 1, 1000)], "total": 1000, **bad}
    invoices, errors = run([photo(**args)])
    assert errors
    with pytest.raises(ValueError):
        core.fill_template(template(), invoices)


def test_continuation_overlap_counted_once():
    a, b = line("A", 1, 1000), line("B", 1, 2000)
    invoices, errors = run([photo([a, b], None), photo([b], 3000, "b.jpg")])
    assert errors == [] and len(invoices) == 1 and len(invoices[0].rows) == 2
    assert invoices[0].warnings


def test_same_customer_and_date_stay_separate():
    invoices, errors = run([photo([line("A", 1, 1000)], 1000),
                            photo([line("B", 1, 2000)], 2000, "b.jpg", "INV2")])
    assert errors == [] and len(invoices) == 2


def test_possible_duplicate_without_number():
    pair = [photo([line("A", 1, 1000)], 1000, n, None) for n in ("a.jpg", "b.jpg")]
    assert run(pair)[1]
    pair[1].skip = True
    assert run(pair)[1] == []


def test_unclear_needs_review():
    p = photo([line("A", 1, 1000)], 1000)
    p.page.unclear.append("harga buram")
    assert run([p])[1]
    p.reviewed = True
    assert run([p])[1] == []


def test_mixed_units_total():
    data = [("Produk A", .4, 10000, "kg", None), ("Produk B", .3, 20000, "kg", None),
            ("Produk C", 2, 30000, "bunch", .15), ("Produk D", 3, 40000, "box", .3)]
    lines = [line(n, q, p, u, weight=w) for n, q, p, u, w in data]
    invoices, errors = run([photo(lines, 55000)])
    assert errors == [] and invoices[0].total == 55000
