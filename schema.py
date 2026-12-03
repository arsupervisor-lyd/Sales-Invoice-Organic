"""Bentuk data yang dibaca dari satu foto."""
from pydantic import BaseModel, Field


class Line(BaseModel):
    name: str = Field(description="Nama produk persis seperti di foto")
    order_qty: float | None = Field(description="Jumlah yang dipesan")
    order_unit: str | None = Field(description="Satuan pesanan: kg, gram, box, bunch, pcs, pack")
    price_unit: str | None = Field(description="Satuan harga, misalnya kg")
    pack_weight_kg: float | None = Field(description="Berat per box/bunch dalam kg jika tertulis")
    unit_price: float | None = Field(description="Harga satuan dalam rupiah, bukan total")
    line_total: float | None = Field(description="Total baris jika tercetak")


class Page(BaseModel):
    is_invoice: bool = Field(description="True jika foto adalah proforma invoice")
    invoice_number: str | None
    delivery_company: str | None = Field(description="Nama perusahaan pada Alamat Pengiriman")
    delivery_date: str | None = Field(description="Tanggal pengiriman, format YYYY-MM-DD")
    lines: list[Line]
    total_price: float | None = Field(description="Total Price tercetak di halaman ini")
    unclear: list[str] = Field(description="Bagian yang buram, terpotong, atau meragukan")
