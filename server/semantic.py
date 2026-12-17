# Implements local Model2Vec similarity for evidence ordering. The separate percentage
# calculation lives in jobs.match.
"""CPU-only inference with local Model2Vec weights. No resume text is cached."""

import functools
import json
import math
import re
import struct
import unicodedata
from pathlib import Path


# Load the vocabulary and binary table once. The same files are bundled for the standalone
# browser encoder.
@functools.lru_cache(1)
def resources():
    folder = Path(__file__).resolve().parents[1] / "web/public/semantic"
    words = json.loads((folder / "vocab.json").read_text())
    return {word: i for i, word in enumerate(words)}, (folder / "weights.bin").read_bytes()


# Look up word pieces and accumulate their scaled 64-dimensional vectors. Normalize the sum so
# the dot product compares direction.
def encode(text):
    vocab, weights = resources()
    vector = [0.0] * 64
    clean = "".join(
        x for x in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(x)
    )
    for token in re.findall(r"[a-z0-9]+|[^\w\s]", clean)[:512]:
        if len(token) > 100:
            continue
        start = 0
        while start < len(token):
            end = len(token)
            while end > start:
                idx = vocab.get(("##" if start else "") + token[start:end])
                if idx is not None:
                    break
                end -= 1
            if end == start:
                break
            scale, *values = struct.unpack_from("<f64b", weights, idx * 68)
            for k, val in enumerate(values):
                vector[k] += val * scale
            start = end
    norm = math.sqrt(sum(x * x for x in vector)) or 1
    return [x / norm for x in vector]


def similarity(a, b):
    return sum(x * y for x, y in zip(a, b))
