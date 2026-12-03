import hashlib
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

import core
from reader import read_photo
from schema import Line

HERE = Path(__file__).parent
LABELS = {"name": "Nama produk", "order_qty": "Qty pesan", "order_unit": "Satuan pesan",
          "price_unit": "Satuan harga", "pack_weight_kg": "Berat per box/bunch (kg)",
          "unit_price": "Harga satuan", "line_total": "Total baris"}
TEXT = ("name", "order_unit", "price_unit")


def to_frame(lines):
    frame = pd.DataFrame([l.model_dump() for l in lines], columns=list(LABELS))
    for col in LABELS:
        frame[col] = frame[col].astype("object" if col in TEXT else "float64")
    return frame


def to_lines(frame):
    lines = []
    for record in frame.to_dict("records"):
        clean = {k: (None if pd.isna(v) or v == "" else v) for k, v in record.items()}
        if any(v is not None for v in clean.values()):
            clean["name"] = clean["name"] or ""
            lines.append(Line(**clean))
    return lines


def load_customers():
    path = HERE / "customers.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    uploaded = st.sidebar.file_uploader("Daftar customer (customers.json)", type="json")
    return json.loads(uploaded.getvalue()) if uploaded else None


st.set_page_config(page_title="Invoice Organik", layout="wide")
st.title("Proforma Invoice ke Template Excel")

customers = load_customers()
if not customers:
    st.info("Unggah customers.json di sidebar.")
    st.stop()

api_key = os.environ.get("ANTHROPIC_API_KEY") or st.sidebar.text_input("Claude API key", type="password")

local = HERE / "template.xlsx"
upload = st.file_uploader("1. Template Excel", type="xlsx",
                          help="Boleh dikosongkan jika ada template.xlsx di folder aplikasi")
template = upload.getvalue() if upload else (local.read_bytes() if local.exists() else None)
files = st.file_uploader("2. Foto proforma invoice (urutan unggah = urutan di Excel)",
                         type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True)

if st.button("3. Baca foto", disabled=not (files and api_key)):
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    photos, seen = [], {}
    bar = st.progress(0.0)
    try:
        for index, file in enumerate(files):
            data = file.getvalue()
            digest = hashlib.sha256(data).hexdigest()
            name = f"{index + 1}. {file.name}"
            if digest in seen:
                page = seen[digest].model_copy(update={"lines": [], "unclear": []})
                photos.append(core.Photo(name, page, skip=True))
            else:
                page = read_photo(client, data)
                code = core.match_customer(page.delivery_company, customers)
                photos.append(core.Photo(name, page, customer=code))
            seen.setdefault(digest, page)
            bar.progress((index + 1) / len(files))
    except Exception as error:  # tampilkan, jangan lanjutkan dengan data separuh
        st.error(f"Gagal membaca {file.name}: {error}")
    else:
        core.auto_group(photos)
        st.session_state.photos = photos
        st.session_state.images = [f.getvalue() for f in files]
        st.session_state.run = st.session_state.get("run", 0) + 1

if "photos" not in st.session_state:
    st.stop()

st.subheader("4. Periksa hasil bacaan")
run = st.session_state.run
checked = []
codes = [None] + list(customers)
for i, original in enumerate(st.session_state.photos):
    key = f"{run}-{i}"
    page = original.page
    with st.expander(original.filename, expanded=bool(page.unclear) or original.customer is None):
        a, b, c, d, e = st.columns(5)
        skip = a.checkbox("Lewati (foto ganda)", value=original.skip, key=f"skip{key}")
        group = b.number_input("Invoice ke-", 0, 999, original.group, key=f"group{key}")
        customer = c.selectbox(f"Customer (di foto: {page.delivery_company or '-'})", codes,
                               index=codes.index(original.customer),
                               format_func=lambda x: "(pilih)" if x is None else f"{x} {customers[x]}",
                               key=f"cust{key}")
        day = d.text_input("Tanggal kirim (DD/MM/YYYY)",
                           value=(core.parse_date(page.delivery_date).strftime("%d/%m/%Y")
                                  if core.parse_date(page.delivery_date) else ""), key=f"date{key}")
        total = e.number_input("Total Price di foto", value=page.total_price, key=f"total{key}")
        frame = st.data_editor(to_frame(page.lines), num_rows="dynamic", key=f"lines{key}",
                               column_config=LABELS, use_container_width=True)
        for note in page.unclear:
            st.warning(note)
        reviewed = st.checkbox("Sudah saya cek dengan foto asli", key=f"ok{key}")
        st.image(st.session_state.images[i], width=500)
    edited = page.model_copy(update={
        "delivery_date": day or None, "total_price": total, "lines": to_lines(frame),
        # nama perusahaan yang dipilih manual tidak lagi dianggap bermasalah
        "delivery_company": customers[customer] if customer else page.delivery_company,
    })
    checked.append(core.Photo(original.filename, edited, int(group), customer, skip, reviewed))

invoices, errors = core.build_invoices(checked, customers)
st.subheader("5. Ringkasan per foto")
st.dataframe(pd.DataFrame(core.summary(checked, invoices, customers)), use_container_width=True)
for invoice in invoices:
    for warning in invoice.warnings:
        st.warning(f"Invoice {invoice.group}: {warning}")

if errors:
    st.error("Perbaiki dulu sebelum download:\n\n" + "\n".join(f"- {e}" for e in errors))
elif template is None:
    st.info("Unggah template Excel.")
else:
    try:
        result = core.fill_template(template, invoices)
    except ValueError as error:
        st.error(str(error))
    else:
        st.success("Semua total cocok.")
        st.download_button("6. Download Excel", result, "sales-invoice-organik.xlsx")
