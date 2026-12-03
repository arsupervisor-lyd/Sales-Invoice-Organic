# Proforma Invoice ke Template Excel

Unggah beberapa foto proforma invoice, periksa hasil bacaannya, lalu download
sheet `Template` yang sudah terisi.

## Menjalankan

1. Pasang Python 3.10+, lalu: `pip install -r requirements.txt`
2. Siapkan `customers.json` (contoh format: `customers.example.json`).
3. Siapkan Claude API key dari https://platform.claude.com. Pemakaiannya berbayar
   dan terpisah dari langganan Claude. Isi di sidebar atau variabel `ANTHROPIC_API_KEY`.
4. Jalankan: `streamlit run app.py`

Foto invoice dikirim ke Claude API untuk dibaca.

## Isi kolom

| Kolom | Isi |
|---|---|
| A | Kode customer, baris pertama tiap invoice |
| C | PT. LYD BALI ORGANIC, baris pertama |
| D | Tanggal pengiriman DD/MM/YYYY, baris pertama |
| L | PURCHASE FRUIT AND VEGETABLE, baris pertama |
| AW | 101514, tiap baris produk |
| AX | Qty mengikuti satuan harga |
| AY | Harga satuan |
| BB | Nama produk |

Data mulai baris 2, dengan satu baris kosong antarinvoice. Judul di baris 1 tidak diubah.
Download dikunci selama total tidak cocok, data tidak terbaca, atau perusahaan tidak dikenal.

## Tes

`pytest`
