"""Aturan pengisian sheet "Template". Tidak bergantung pada Streamlit atau API."""
from __future__ import annotations

import io
import re
from copy import copy
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import openpyxl
from openpyxl.utils import column_index_from_string

from schema import Line, Page

BRANCH = "PT. LYD BALI ORGANIC"
DESCRIPTION = "PURCHASE FRUIT AND VEGETABLE"
ITEM_NO = 101514
SHEET = "Template"
COLUMNS = ("A", "C", "D", "L", "AW", "AX", "AY", "BB")
TOLERANCE = Decimal("0.5")  # rupiah, hanya untuk pembulatan


def dec(value) -> Decimal:
    return Decimal(str(value))


def norm_name(text: str | None) -> str:
    text = re.sub(r"[^A-Z0-9]+", " ", (text or "").upper()).strip()
    return re.sub(r"^(PT|CV|UD) ", "", text)


def match_customer(company: str | None, customers: dict[str, str]) -> str | None:
    """Kode customer hanya jika nama cocok persis (huruf besar dan tanda baca diabaikan).
    Nama gabungan seperti SATU/DUA FARM juga cocok per bagian. Tidak ada tebakan."""
    wanted = norm_name(company)
    if not wanted:
        return None
    for code, name in customers.items():
        aliases = {norm_name(name)}
        if "/" in name:
            first, second = name.split("/", 1)
            aliases |= {norm_name(first), norm_name(second)}
            tail = second.split()[-1]
            aliases.add(norm_name(f"{first} {tail}"))
        if wanted in aliases:
            return code
    return None


UNITS = {"kg": "kg", "kgs": "kg", "kilo": "kg", "kilogram": "kg",
         "g": "gram", "gr": "gram", "gram": "gram", "grams": "gram",
         "box": "box", "boxes": "box", "bunch": "bunch", "bunches": "bunch",
         "pc": "pcs", "pcs": "pcs", "piece": "pcs", "pieces": "pcs",
         "pack": "pack", "packs": "pack"}


def unit(text: str | None) -> str | None:
    if not text or not str(text).strip():
        return None
    key = str(text).strip().lower().rstrip(".")
    return UNITS.get(key, key)


def quantity(line: Line) -> tuple[Decimal | None, str | None]:
    """Nilai kolom AX mengikuti satuan harga. Mengembalikan (qty, masalah)."""
    if line.order_qty is None or line.order_qty <= 0:
        return None, "qty tidak terbaca"
    ordered, priced = unit(line.order_unit), unit(line.price_unit)
    if ordered is None or priced is None:
        return None, "satuan pesanan atau satuan harga tidak terbaca"
    qty = dec(line.order_qty)
    if ordered == priced:
        return qty, None
    if priced == "kg" and ordered == "gram":
        return qty / 1000, None
    if priced == "kg":
        if line.pack_weight_kg is None or line.pack_weight_kg <= 0:
            return None, f"berat per {ordered} tidak diketahui"
        return qty * dec(line.pack_weight_kg), None
    return None, f"tidak bisa mengubah {ordered} ke {priced}"


@dataclass
class Photo:
    filename: str
    page: Page
    group: int = 0              # nomor invoice di hasil; 0 = belum ditentukan
    customer: str | None = None  # kode C.xxxxx
    skip: bool = False           # foto ganda
    reviewed: bool = False       # pengguna sudah mengecek catatan "tidak jelas"


@dataclass
class Invoice:
    group: int
    customer: str | None
    date: date | None
    rows: list[tuple[str, Decimal, Decimal]]  # (nama, AX, AY)
    total_photo: Decimal | None
    files: list[str]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((q * p for _, q, p in self.rows), Decimal(0))


def parse_date(text: str | None) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime((text or "").strip(), fmt).date()
        except ValueError:
            pass
    return None


def line_key(line: Line):
    return (norm_name(line.name), line.order_qty, unit(line.order_unit), line.unit_price)


def auto_group(photos: list[Photo]) -> None:
    """Foto dengan nomor invoice sama digabung. Sisanya jadi invoice sendiri,
    kecuali halaman tanpa nomor dan tanpa nama perusahaan (harus ditentukan pengguna)."""
    by_number: dict[str, int] = {}
    last = 0
    for photo in photos:
        if photo.skip:
            photo.group = 0
            continue
        number = norm_name(photo.page.invoice_number)
        if number and number in by_number:
            photo.group = by_number[number]
        elif not number and not photo.page.delivery_company:
            photo.group = 0
        else:
            last += 1
            photo.group = last
            if number:
                by_number[number] = last


def _single(values, label, errors):
    found = {v for v in values if v is not None}
    if len(found) > 1:
        errors.append(f"{label} berbeda antarhalaman: {', '.join(sorted(map(str, found)))}")
        return None
    if not found:
        errors.append(f"{label} tidak terbaca atau tidak ada di daftar")
        return None
    return found.pop()


def _merge_lines(members: list[Photo]) -> tuple[list, list]:
    """Pisahkan produk unik dan produk yang berulang di halaman lanjutan."""
    kept, repeated, earlier = [], [], []
    for photo in members:
        pool = list(earlier)
        for line in photo.page.lines:
            item = (photo.filename, line)
            if line_key(line) in pool:
                pool.remove(line_key(line))
                repeated.append(item)
            else:
                kept.append(item)
                earlier.append(line_key(line))
    return kept, repeated


def _rows(items, errors):
    rows = []
    for filename, line in items:
        qty, problem = quantity(line)
        where = f"{filename} / {line.name or '(tanpa nama)'}"
        if not line.name or not line.name.strip():
            errors.append(f"{where}: nama produk kosong")
        if problem:
            errors.append(f"{where}: {problem}")
        if line.unit_price is None or line.unit_price <= 0:
            errors.append(f"{where}: harga satuan tidak terbaca")
        elif qty is not None:
            price = dec(line.unit_price)
            if line.line_total is not None and abs(qty * price - dec(line.line_total)) > TOLERANCE:
                errors.append(f"{where}: {qty} x {price} tidak sama dengan total baris {dec(line.line_total)}")
            rows.append((line.name, qty, price))
    return rows


def build_invoices(photos: list[Photo], customers: dict[str, str]) -> tuple[list[Invoice], list[str]]:
    errors: list[str] = []
    active = [p for p in photos if not p.skip]
    for p in active:
        if p.group <= 0:
            errors.append(f"{p.filename}: tentukan nomor invoice (halaman tanpa identitas)")
        if p.page.unclear and not p.reviewed:
            errors.append(f"{p.filename}: ada bagian tidak jelas yang belum dicek: {'; '.join(p.page.unclear)}")
        if not p.page.is_invoice:
            errors.append(f"{p.filename}: bukan proforma invoice, tandai untuk dilewati")

    invoices = []
    # urutan invoice mengikuti urutan foto pertamanya
    for group in dict.fromkeys(p.group for p in active if p.group > 0):
        members = [p for p in active if p.group == group]
        errs, warns = [], []
        customer = _single((p.customer if p.customer in customers else None for p in members),
                           "Customer", errs)
        for p in members:
            if p.page.delivery_company and p.customer not in customers:
                errs.append(f"{p.filename}: perusahaan '{p.page.delivery_company}' tidak ada di daftar")
        day = _single((parse_date(p.page.delivery_date) for p in members), "Tanggal pengiriman", errs)
        total = _single((None if p.page.total_price is None else dec(p.page.total_price) for p in members),
                        "Total Price", errs)

        kept, repeated = _merge_lines(members)
        items = kept
        if repeated:
            names = ", ".join(line.name for _, line in repeated)
            probe: list[str] = []
            sum_kept = sum((q * p for _, q, p in _rows(kept, probe)), Decimal(0))
            every = [(p.filename, line) for p in members for line in p.page.lines]
            sum_all = sum((q * p for _, q, p in _rows(every, probe)), Decimal(0))
            if total is not None and abs(sum_kept - total) <= TOLERANCE:
                warns.append(f"produk berulang antarhalaman dihitung sekali: {names}")
            elif total is not None and abs(sum_all - total) <= TOLERANCE:
                items = every
                warns.append(f"produk berulang dipertahankan karena Total Price cocok: {names}")
            else:
                errs.append(f"produk berulang antarhalaman, cek manual: {names}")
        rows = _rows(items, errs)
        if not rows:
            errs.append("tidak ada produk yang bisa diisi")
        invoice = Invoice(group, customer, day, rows, total, [p.filename for p in members], errs, warns)
        if total is not None and abs(invoice.total - total) > TOLERANCE:
            errs.append(f"total hitung {invoice.total:,.0f} berbeda dengan Total Price {total:,.0f}")
        invoices.append(invoice)

    # dua invoice dengan isi identik tanpa nomor pembeda kemungkinan foto ganda
    seen = {}
    for inv in invoices:
        members = [p for p in active if p.group == inv.group]
        key = (inv.customer, inv.date, inv.total_photo, tuple(inv.rows))
        if key in seen and inv.rows:
            other, other_members = seen[key]
            numbered = all(p.page.invoice_number for p in members + other_members)
            if not numbered and not all(p.reviewed for p in members):
                inv.errors.append(f"isinya sama persis dengan invoice {other}: lewati jika foto ganda, "
                                  "atau centang 'sudah dicek' jika memang invoice berbeda")
        else:
            seen[key] = (inv.group, members)

    if not invoices:
        errors.append("belum ada invoice untuk diisi")
    for inv in invoices:
        errors += [f"Invoice {inv.group}: {e}" for e in inv.errors]
    return invoices, errors


def fill_template(template: bytes, invoices: list[Invoice]) -> bytes:
    if any(i.errors for i in invoices):
        raise ValueError("Masih ada invoice bermasalah")
    wb = openpyxl.load_workbook(io.BytesIO(template))
    if SHEET not in wb.sheetnames:
        raise ValueError(f'Sheet "{SHEET}" tidak ada di template')
    ws = wb[SHEET]
    styles = {c: copy(ws[f"{c}2"]._style) for c in COLUMNS}
    date_as_cell = isinstance(ws["D2"].value, (date, datetime))

    # kosongkan hanya kolom yang diisi, termasuk sisa kode AW
    for row in range(2, ws.max_row + 1):
        for c in COLUMNS:
            ws.cell(row, column_index_from_string(c)).value = None

    def put(col, row, value):
        cell = ws[f"{col}{row}"]
        cell._style = copy(styles[col])
        cell.value = value

    row = 2
    for index, inv in enumerate(invoices):
        if index:
            row += 1  # tepat 1 baris kosong antarinvoice
        for position, (name, qty, price) in enumerate(inv.rows):
            if position == 0:
                put("A", row, inv.customer)
                put("C", row, BRANCH)
                if date_as_cell:
                    put("D", row, inv.date)
                    ws[f"D{row}"].number_format = "DD/MM/YYYY"
                else:
                    put("D", row, inv.date.strftime("%d/%m/%Y"))
                put("L", row, DESCRIPTION)
            put("AW", row, ITEM_NO)
            put("AX", row, float(qty))
            put("AY", row, float(price))
            put("BB", row, name.strip())
            row += 1
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def summary(photos: list[Photo], invoices: list[Invoice], customers: dict[str, str]) -> list[dict]:
    result = []
    by_group = {i.group: i for i in invoices}
    for p in photos:
        inv = by_group.get(p.group)
        if p.skip or inv is None:
            result.append({"Foto": p.filename, "Status": "Dilewati (ganda)" if p.skip else "Belum ditentukan"})
            continue
        first = inv.files[0] == p.filename
        result.append({
            "Foto": p.filename,
            "Invoice": inv.group,
            "Pelanggan": customers.get(inv.customer, "?"),
            "Tanggal": inv.date.strftime("%d/%m/%Y") if inv.date else "?",
            "Jumlah produk": len(inv.rows) if first else None,
            "Total hitung": float(inv.total) if first else None,
            "Total Price foto": float(inv.total_photo) if first and inv.total_photo is not None else None,
            "Status": ("Perlu dicek" if inv.errors else "Cocok") if first else "Halaman lanjutan",
        })
    return result
