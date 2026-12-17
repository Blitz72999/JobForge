// Load the local vocabulary and weights for text similarity. The resulting vectors help rank
// relevant passages in the browser.
// Local Model2Vec with WordPiece tokenization and per-token int8 weights.
let resources: Promise<{ vocab: Map<string, number>; weights: DataView }>;
export async function encoder() {
  resources ??= Promise.all([
    fetch("/semantic/vocab.json").then((r) => r.json()),
    fetch("/semantic/weights.bin").then((r) => r.arrayBuffer()),
  ]).then(([words, data]: [string[], ArrayBuffer]) => {
    if (data.byteLength !== words.length * 68)
      throw Error("Incomplete model. Reload and try again.");
    return {
      vocab: new Map(words.map((word, i) => [word, i])),
      weights: new DataView(data),
    };
  });
  const { vocab, weights } = await resources;
  return (text: string) => {
    const vec = new Float64Array(64);
    for (const word of (
      text
        .normalize("NFD")
        .toLowerCase()
        .replace(/\p{M}/gu, "")
        .match(/[a-z0-9]+|[^\w\s]/g) || []
    ).slice(0, 512)) {
      if (word.length > 100) continue;
      let start = 0;
      while (start < word.length) {
        let end = word.length,
          index;
        while (end > start) {
          index = vocab.get((start ? "##" : "") + word.slice(start, end));
          if (index !== undefined) break;
          end--;
        }
        if (index === undefined) break;
        const offset = index * 68,
          scale = weights.getFloat32(offset, true);
        for (let k = 0; k < 64; k++)
          vec[k] += weights.getInt8(offset + 4 + k) * scale;
        start = end;
      }
    }
    const norm = Math.hypot(...vec) || 1;
    return vec.map((x) => x / norm);
  };
}
export function dot(a: Float64Array, b: Float64Array) {
  return a.reduce((sum, x, i) => sum + x * b[i], 0);
}
