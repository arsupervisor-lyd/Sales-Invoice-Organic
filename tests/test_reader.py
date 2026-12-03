import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
import reader

PAGE = {"is_invoice": True, "invoice_number": "INV1", "delivery_company": "TOKO CONTOH",
        "delivery_date": "2026-11-22", "total_price": 3000, "unclear": [],
        "lines": [{"name": "Produk A", "order_qty": 0.3, "order_unit": "kg", "price_unit": "kg",
                   "pack_weight_kg": None, "unit_price": 10000, "line_total": None}]}


class Reply:
    def __init__(self, code, body):
        self.status_code, self.body, self.text = code, body, json.dumps(body)

    def json(self):
        return self.body


def ok():
    return Reply(200, {"status": "completed", "steps": [
        {"type": "thought"},
        {"type": "model_output", "content": [{"type": "text", "text": json.dumps(PAGE)}]}]})


def picture():
    out = io.BytesIO()
    Image.new("RGB", (40, 40)).save(out, "PNG")
    return out.getvalue()


def fake(monkeypatch, *replies):
    sent, queue = [], list(replies)

    def post(url, **kwargs):
        sent.append((url, kwargs))
        return queue.pop(0)

    monkeypatch.setattr(reader.requests, "post", post)
    monkeypatch.setattr(reader.time, "sleep", lambda s: None)
    return sent


def test_schema_is_flat():
    schema = reader.gemini_schema()
    text = json.dumps(schema)
    assert "$ref" not in text and "anyOf" not in text and "$defs" not in text
    line = schema["properties"]["lines"]["items"]
    assert line["properties"]["name"]["type"] == "string"
    assert line["properties"]["order_qty"]["type"] == ["number", "null"]
    assert set(line["required"]) == set(line["properties"])


def test_request_and_result(monkeypatch):
    sent = fake(monkeypatch, ok())
    page = reader.read_photo("kunci-tes", picture())
    assert page.lines[0].name == "Produk A" and page.total_price == 3000
    url, kwargs = sent[0]
    assert url == reader.URL and "kunci-tes" not in url
    assert kwargs["headers"]["x-goog-api-key"] == "kunci-tes"
    assert kwargs["json"]["store"] is False
    assert kwargs["json"]["input"][1]["mime_type"] == "image/jpeg"


def test_retries_rate_limit(monkeypatch):
    sent = fake(monkeypatch, Reply(429, {"error": {"message": "limit"}}), ok())
    assert reader.read_photo("k", picture()).is_invoice
    assert len(sent) == 2


@pytest.mark.parametrize("reply", [
    Reply(400, {"error": {"message": "API key not valid"}}),
    Reply(200, {"status": "failed", "steps": []}),
    Reply(200, {"status": "completed", "steps": []}),
])
def test_failures_raise(monkeypatch, reply):
    fake(monkeypatch, reply)
    with pytest.raises(RuntimeError):
        reader.read_photo("k", picture())
