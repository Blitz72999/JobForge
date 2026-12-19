// The standalone workspace has no Python server. Use the same heading catalog
// and conservative boundaries as server/resume_sections.py for local uploads.
import names from "../../server/resume_sections.json";
import type { Data } from "./api";
import { detect, items } from "./localMatch";

const compact = (s: string) =>
  s
    .normalize("NFKC")
    .toLowerCase()
    .replaceAll("&", "and")
    .replaceAll("/", "and")
    .replace(/[^a-z0-9]/g, "")
    .replace(/continued$/, "");
const fields = new Map<string, string>();
for (const [field, labels] of Object.entries(names))
  for (const label of labels) fields.set(compact(label), field);

// Only the shared catalog supplies patterns. Require a colon and a clear
// boundary for embedded labels, or a leading all-caps heading on its own.
const labels = Object.values(names).flat();
const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const inline = new RegExp(
  "(?<!\\S)(" + labels.map(escaped).join("|") + ")\\s*[:：]",
  "gi",
);
const runIn = new RegExp(
  "^(" +
    labels
      .filter(
        (x) =>
          x.includes(" ") ||
          [
            "summary",
            "experience",
            "education",
            "skills",
            "certifications",
          ].includes(x),
      )
      .map((x) => escaped(x.toUpperCase()))
      .join("|") +
    ") +(?=[A-Z\\d])",
);
function separateLabels(line: string) {
  if (!/[:：]/.test(line)) return [line];
  const lines: string[] = [];
  let start = 0;
  for (const match of line.matchAll(inline)) {
    if (match.index === start) continue;
    const prefix = line.slice(start, match.index).trimEnd();
    if (
      prefix &&
      (match[1] === match[1].toUpperCase() || /[.|;•]$/.test(prefix))
    ) {
      lines.push(prefix.replace(/[|;• ]+$/, ""));
      start = match.index;
    }
  }
  return [...lines, line.slice(start)];
}

function heading(raw: string): [string, string] | undefined {
  const line = raw.replace(/^(?:[•#*▪►▶\s_–—-]+|\d{1,2}[.)]\s*)+/, "");
  const full = line.length <= 90 && fields.get(compact(line));
  if (full) return [full, ""];
  const separators = [
    ...line.slice(0, 91).matchAll(/[:：\t|]|\s+[-–—•]\s+|[ ]{2,}/g),
  ];
  for (const match of separators.reverse()) {
    const field = fields.get(compact(line.slice(0, match.index)));
    if (field) return [field, line.slice(match.index + match[0].length).trim()];
  }
  const match = line.match(runIn);
  if (match)
    return [fields.get(compact(match[1]))!, line.slice(match[0].length)];
}

// Preserve paragraph breaks, tab stops and line breaks that textContent
// flattens. Table columns with separate headings are read independently.
export function wordText(doc: Document) {
  const read = (node: Element): string => {
    const children = Array.from(node.children);
    if (node.localName === "tbl") {
      const rows = children
        .filter((x) => x.localName === "tr")
        .map((row) =>
          Array.from(row.children)
            .filter((x) => x.localName === "tc")
            .map(read),
        );
      if (
        rows.some(
          (row) => row.filter((x) => heading(x.split("\n")[0])).length >= 2,
        )
      ) {
        const columns: string[][] = [];
        for (const row of rows)
          row.forEach((v, i) => (columns[i] ??= []).push(v));
        return columns.flat().join("\n");
      }
      return rows
        .map((row) =>
          row.join(
            row.some((x) => x.includes("\n") || heading(x)) ? "\n" : "\t",
          ),
        )
        .join("\n");
    }
    if (node.localName === "p")
      return Array.from(node.getElementsByTagNameNS("*", "*"), (x) => {
        if (x.localName === "tab") return "\t";
        if (["br", "cr"].includes(x.localName)) return "\n";
        return x.localName === "t" ? x.textContent : "";
      })
        .join("")
        .trim();
    return children.map(read).filter(Boolean).join("\n");
  };
  return read(doc.documentElement);
}

type Run = { x: number; y: number; text: string };
// Only reorder pages when widely separated headings support two columns.
// Preserve pdf.js reading order on single-column pages and rotated scans.
export function pdfColumns(runs: Run[], plain: string, width: number) {
  const labels = runs.filter((r) => heading(r.text));
  if (labels.length < 2) return plain;
  const left = Math.min(...labels.map((r) => r.x));
  const right = Math.min(
    ...labels.map((r) => r.x).filter((x) => x - left > width * 0.24),
  );
  if (!Number.isFinite(right)) return plain;
  const top = Math.max(...labels.map((r) => r.y));
  const cols: Run[][] = [[], [], []];
  for (const r of runs)
    cols[r.y > top + 3 ? 0 : r.x < right - width * 0.04 ? 1 : 2].push(r);
  if (cols[1].length < 2 || cols[2].length < 2) return plain;
  const lines: string[] = [];
  for (const col of cols) {
    let last: number | undefined;
    for (const r of col.sort((a, b) => b.y - a.y || a.x - b.x)) {
      if (last !== undefined && Math.abs(last - r.y) < 2)
        lines[lines.length - 1] += " " + r.text;
      else lines.push(r.text);
      last = r.y;
    }
  }
  return lines.join("\n");
}

const academic = /\b(?:university|college|high school|polytechnic)\b/i;
const degree =
  /^(?:bachelor|master|associate)(?:'s|’s)? (?:of|in|degree)|^(?:[bm]\.?(?:sc|s|a|ba)|ph\.?d)\b/i;
const dates =
  /\b(?:19|20)\d{2}\s*(?:[–—-]|to)\s*(?:present|current|now|(?:[a-z]{3,9}\.? |\d{1,2}\/)?(?:19|20)\d{2})\b/i;
const intro = ["intro", "summary", "contact"];
function infer(line: string, next: string, section: string) {
  if (line.length > 180 || /^[-•*]/.test(line)) return;
  if (
    degree.test(line) ||
    (academic.test(line) &&
      (degree.test(next) ||
        (/\b(?:19|20)\d{2}$/.test(line) && !dates.test(line))))
  )
    return "education";
  if (
    intro.includes(section) &&
    line.split(/[,;|•]/).length >= 3 &&
    detect(line).length >= 2 &&
    !line.endsWith(".") &&
    !dates.test(line)
  )
    return "skills";
  if (
    [...intro, "skills"].includes(section) &&
    (dates.test(line) ||
      (next.search(dates) === 0 && !/[.!?]$/.test(line) && line.length < 90))
  )
    return "experience";
}

export function resumeSections(text: string, pdf: boolean) {
  const raw = text
    .split(/[\r\n]+/)
    .flatMap(separateLabels)
    .map((x) => x.trim())
    .filter(Boolean);
  const lines: string[] = [];
  for (let i = 0; i < raw.length; i++) {
    let s = raw[i];
    if (pdf && /\|\s*\|\s*\d+$/.test(s) && raw.length > 1) continue;
    if (
      s.length < 40 &&
      raw[i + 1] &&
      !heading(s) &&
      heading(s + " " + raw[i + 1])
    )
      s += " " + raw[++i];
    lines.push(s);
  }
  const out: Data = { name: "" };
  if (
    lines[0]?.includes("@") &&
    lines[0].includes("|") &&
    !lines[0].split("|")[0].includes("@")
  ) {
    const pos = lines[0].indexOf("|");
    lines.splice(
      0,
      1,
      lines[0].slice(0, pos).trim(),
      lines[0].slice(pos + 1).trim(),
    );
  }
  if (lines[0] && !heading(lines[0]) && !lines[0].includes("@"))
    out.name = lines.shift()!.slice(0, 140);
  let section = "intro",
    categorized = false;
  const chunks: Record<string, string[]> = {};
  for (let [i, line] of lines.entries()) {
    const head = heading(line);
    if (head) {
      section = head[0];
      categorized = false;
      if (section !== "unassigned") line = head[1];
      if (!line) continue;
    }
    if (intro.includes(section)) {
      if (
        line.includes("@") &&
        line.includes("|") &&
        /^[^|]+, [A-Z]{2}(?: \d{5})?$/.test(line.split("|")[0].trim())
      ) {
        out.location = line.split("|")[0].trim();
        line = line.slice(line.indexOf("|") + 1).trim();
      }
      for (const [k, re] of Object.entries({
        email: /[\w.+-]+@[\w.-]+\.\w+/,
        phone: /(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}/,
        links: /(?:https?:\/\/|(?:www\.)?linkedin\.com\/)\S+/,
      })) {
        const match = line.match(re)?.[0];
        if (match) {
          out[k] = match;
          line = line.replace(match, "").replace(/^[|, ]+|[|, ]+$/g, "");
        }
      }
      if (
        !line ||
        /^(?:e-?mail|phone|mobile|tel|linkedin|website)\s*:$/i.test(line)
      )
        continue;
      if (/^[^,|]{1,60}, [A-Z]{2}(?: \d{5})?$/.test(line)) {
        out.location = line;
        continue;
      }
    }
    if (!head) {
      const guess = infer(line, lines[i + 1] || "", section);
      if (guess) section = guess;
      else if (
        intro.includes(section) &&
        ((section === "intro" && /^[-•*] /.test(line)) ||
          (/^[A-Z ]{4,45}:?$/.test(line) &&
            line.includes(" ") &&
            !detect(line).length) ||
          (section === "intro" &&
            (chunks.summary || []).join("").length + line.length > 600))
      )
        section = "unassigned";
    }
    const field =
      section === "intro"
        ? "summary"
        : section === "contact"
          ? "unassigned"
          : section;
    const parts = (chunks[field] ??= []);
    const last = parts.at(-1) || "";
    let wrap =
      pdf &&
      ["experience", "projects"].includes(field) &&
      /^[•-] /.test(last) &&
      !/[.!?]$/.test(last) &&
      !/[|•]/.test(line) &&
      !line.startsWith("- ") &&
      !dates.test(line);
    if (field === "skills") {
      const label = /^[\w &/()-]{2,55}:\s*/.test(line);
      categorized ||= label;
      line = line
        .replace(/^[\w &/()-]{2,55}:\s*/, "")
        .replace(/^[-*•▪]\s*/, "")
        .replaceAll("\t", ", ");
      if (!line) continue;
      wrap =
        last.endsWith(",") ||
        (pdf && categorized && !label && !head && !detect(line).length);
    }
    if (wrap && last) parts[parts.length - 1] += " " + line;
    else parts.push(line);
  }
  for (const [field, parts] of Object.entries(chunks))
    if (parts.length) out[field] = parts.join("\n");
  out.skills = [...new Set([...items(out.skills), ...detect(text)])].join(", ");
  return out;
}
