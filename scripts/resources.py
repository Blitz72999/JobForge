# Release-time conversion of upstream geographic and embedding data. Runtime search and ranking
# read the resulting assets locally.
"""Build offline ZIP centroids and local int8 Model2Vec assets from upstream data."""

import hashlib
import json
import struct
import sys
from pathlib import Path

import zipcodes

out = Path(__file__).resolve().parents[1] / "web/public"
source = Path(sys.argv[1])
zips = [
    [x["zip_code"], x["city"], x["state"], round(float(x["lat"]), 4), round(float(x["long"]), 4)]
    for x in zipcodes.list_all()
    if x.get("lat") and x.get("long") and x["active"]
]
(out / "locations.json").write_text(json.dumps(zips, separators=(",", ":")))
out = out / "semantic"
raw = (source / "model.safetensors").read_bytes()
header = struct.unpack_from("<Q", raw)[0]
info = json.loads(raw[8 : 8 + header])["embeddings"]
vocab = json.loads((source / "tokenizer.json").read_text())["model"]["vocab"]
assert info["dtype"] == "F32" and info["shape"] == [len(vocab), 64]
v = sorted(vocab, key=vocab.get)
assert all(vocab[word] == i for i, word in enumerate(v))
(out / "vocab.json").write_text(json.dumps(v, separators=(",", ":")))
with (out / "weights.bin").open("wb") as f:
    for vec in struct.iter_unpack("<64f", raw[header + 8 :]):
        scale = max(map(abs, vec)) / 127 or 1
        f.write(struct.pack("<f64b", scale, *(round(x / scale) for x in vec)))
(out / "NOTICE.txt").write_text(
    "Model2Vec potion-base-2M (MinishLab), MIT. https://huggingface.co/minishlab/potion-base-2M\nQuantized per token to int8 for offline CPU inference. Original model SHA-256 "
    + hashlib.sha256(raw).hexdigest()
    + "\n"
)
