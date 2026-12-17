"""Build the files the site loads: a compact alert list and a semantic search index.

Outputs (all in site/):
  alerts-lite.json   compact alert records, newest first
  embeddings.bin     int8 vectors, one row per alert in alerts-lite.json order
  search-meta.json   model name, dimensions and row count for embeddings.bin

Vectors are made with the same ONNX model file transformers.js loads in the
browser (Xenova/bge-small-en-v1.5, quantized), with CLS pooling and L2
normalization, so query vectors made in the page are directly comparable.
Only alerts that are not already in the previous index are embedded.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

THIS_DIR = Path(__file__).parent.absolute()
SITE_DIR = THIS_DIR / "site"
ALERTS_FILE = THIS_DIR / "alerts.json"
LITE_FILE = SITE_DIR / "alerts-lite.json"
VEC_FILE = SITE_DIR / "embeddings.bin"
META_FILE = SITE_DIR / "search-meta.json"

MODEL_REPO = "Xenova/bge-small-en-v1.5"
MODEL_FILE = "onnx/model_quantized.onnx"
DIM = 384
MAX_TOKENS = 256
BATCH_SIZE = 64


def compact(alert: dict) -> dict | None:
    notification = alert.get("notification") or {}
    ios = notification.get("ios") or {}
    custom = (ios.get("extra") or {}).get("custom") or {}
    dt = custom.get("datetime")
    if not dt:
        return None
    headline = (ios.get("alert") or {}).get("body") or notification.get("alert") or ""
    return {
        "id": alert["airshipId"],
        "h": headline.strip(),
        "s": (custom.get("text") or "").strip(),
        "k": custom.get("targetTopic") or "",
        "l": (ios.get("alert") or {}).get("title") or "",
        "d": dt,
        "u": custom.get("contentURL") or "",
    }


def embed_text(record: dict) -> str:
    return f"{record['h']}\n{record['s']}".strip()


def load_previous_vectors() -> dict[str, np.ndarray]:
    """Map alert id -> int8 vector from the last build, if it used the same model."""
    try:
        meta = json.loads(META_FILE.read_text())
        ids = [r["id"] for r in json.loads(LITE_FILE.read_text())]
        vecs = np.fromfile(VEC_FILE, dtype=np.int8)
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        return {}
    if meta.get("model") != MODEL_REPO or meta.get("dim") != DIM:
        return {}
    if vecs.size != len(ids) * DIM:
        return {}
    vecs = vecs.reshape(len(ids), DIM)
    return {i: vecs[n] for n, i in enumerate(ids)}


def configure_tokenizer(tokenizer) -> object:
    """Truncate to MAX_TOKENS and pad each batch to the length of its longest text.

    tokenizers 1.0 moved encoding from the Tokenizer to a compiled copy;
    requirements.txt is unpinned, so support both the 1.x and the 0.x API.
    Both configurations encode the same texts identically.
    """
    if hasattr(tokenizer, "compile"):
        from tokenizers import Padding, Truncation

        tokenizer.truncation = Truncation(max_length=MAX_TOKENS)
        tokenizer.padding = Padding()
        return tokenizer.compile()
    tokenizer.enable_truncation(MAX_TOKENS)
    tokenizer.enable_padding()
    return tokenizer


class Embedder:
    def __init__(self) -> None:
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        self.tokenizer = configure_tokenizer(
            Tokenizer.from_file(hf_hub_download(MODEL_REPO, "tokenizer.json"))
        )
        self.session = ort.InferenceSession(
            hf_hub_download(MODEL_REPO, MODEL_FILE), providers=["CPUExecutionProvider"]
        )
        self.input_names = {i.name for i in self.session.get_inputs()}

    def __call__(self, texts: list[str]) -> np.ndarray:
        encoded = self.tokenizer.encode_batch(texts)
        feeds = {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
            "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
        }
        feeds = {k: v for k, v in feeds.items() if k in self.input_names}
        hidden = self.session.run(None, feeds)[0]
        cls = hidden[:, 0, :]
        return cls / np.linalg.norm(cls, axis=1, keepdims=True)


def quantize(vectors: np.ndarray) -> np.ndarray:
    return np.clip(np.round(vectors * 127), -127, 127).astype(np.int8)


def main() -> None:
    alerts = json.loads(ALERTS_FILE.read_text())
    records = {}
    for alert in alerts:
        rec = compact(alert)
        if rec:
            records[rec["id"]] = rec  # de-duplicates on id
    records = sorted(records.values(), key=lambda r: r["d"], reverse=True)

    previous = load_previous_vectors()
    missing = [r for r in records if r["id"] not in previous]
    print(f"{len(records)} alerts; {len(records) - len(missing)} cached, {len(missing)} to embed")

    if missing:
        embedder = Embedder()
        for start in range(0, len(missing), BATCH_SIZE):
            batch = missing[start : start + BATCH_SIZE]
            for rec, vec in zip(batch, quantize(embedder([embed_text(r) for r in batch]))):
                previous[rec["id"]] = vec

    matrix = np.stack([previous[r["id"]] for r in records]) if records else np.zeros((0, DIM), np.int8)

    SITE_DIR.mkdir(exist_ok=True)
    LITE_FILE.write_text(json.dumps(records, ensure_ascii=False, separators=(",", ":")))
    matrix.astype(np.int8).tofile(VEC_FILE)
    META_FILE.write_text(
        json.dumps({"model": MODEL_REPO, "dim": DIM, "count": len(records), "scale": 127}, indent=2)
    )


if __name__ == "__main__":
    main()
