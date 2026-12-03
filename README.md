# Proforma Invoice ke Template Excel

Unggah beberapa foto proforma invoice, periksa hasil bacaannya, lalu download
sheet `Template` yang sudah terisi.

## Menjalankan

1. Pasang Python 3.10+, lalu: `pip install -r requirements.txt`
2. Siapkan `customers.json` (contoh format: `customers.example.json`).
3. Buat Gemini API key di https://aistudio.google.com. Isi di sidebar atau variabel
   `GEMINI_API_KEY`. Jangan menulis key di dalam kode atau meng-upload-nya ke GitHub.
   Model bawaan `gemini-3.8-flash`, bisa diganti lewat variabel `GEMINI_MODEL`.
4. Jalankan: `streamlit run app.py`

Foto invoice dikirim ke Gemini API untuk dibaca. Pada paket gratis, Google memakai
isi kiriman untuk meningkatkan produknya; pada paket berbayar tidak. Untuk invoice
perusahaan, gunakan paket berbayar (billing aktif).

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
