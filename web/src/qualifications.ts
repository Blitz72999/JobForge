// Browser counterpart of the qualification parser. Preserve related clauses when splitting a
// posting into individual requirements.
import rules from "../../server/match_rules.json";
import type { Data } from "./api";

// Mirror server/qualifications.py. Only technical skills use comma delimiters.
const marker = /^(?:\d{1,3}[.)]|\(\d{1,3}\))(?:\s+|$)/;
const continuation =
  /^(?:[,;:.)]|(?:and|or|if|with|of|to|including|which|that|in addition|such as)\b)/i;
const duration =
  /\b(?:\d{1,2}\+?|one|two|three|four|five|six|seven|eight|nine|ten)(?:\s*\(\d{1,2}\))?[ -]+(?:years?|yrs?)\b|\b(?:52 weeks?|12 months?)\b/i;
export function experienceLine(text: string) {
  return (
    duration.test(text) &&
    /\b(?:experience|specialized|equivalent|working|performing|managing|supporting)\b|\b\d+\+?\s+years?\b/i.test(
      text,
    )
  );
}
function paragraphs(text: string) {
  const blocks: string[] = [];
  let pending = "";
  for (const part of text
    .replace(/(?<=[.:;])\s+(?=(?:\d{1,3}[.)]|\(\d{1,3}\))\s)/g, "\n")
    .replaceAll("•", "\n• ")
    .split(/[\r\n]/)) {
    let line = part.trim().replace(/\s+/g, " ");
    if (!line) continue;
    const bullet = /^[-*•▪]\s+/.test(line);
    if (bullet) line = line.slice(2);
    if (/^(?:\d{1,3}[.)]|\(\d{1,3}\))$/.test(line)) {
      pending = line;
      continue;
    }
    if (pending) {
      line = pending + " " + line;
      pending = "";
    }
    const prev = blocks.at(-1);
    if (
      prev &&
      !bullet &&
      !marker.test(line) &&
      (/[,:–—(-]$/.test(prev) ||
        (!/[.!?]$/.test(prev) && continuation.test(line)) ||
        (!/[.!?;]$/.test(prev) && /^[a-z]/.test(line)))
    ) {
      blocks[blocks.length - 1] += (/^[,;.)]/.test(line) ? "" : " ") + line;
    } else blocks.push(line);
  }
  return blocks.flatMap((block) =>
    marker.test(block)
      ? [block]
      : block.split(
          /(?<!\b[A-Za-z]\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=\.)\s+(?=[A-Z]|\d{1,2}\+?\s+(?:years?|yrs?)\b)/,
        ),
  );
}

export const identity = (text: string) =>
  text
    .replace(marker, "")
    .trim()
    .replace(/[.;]+$/, "")
    .toLowerCase();

export function requirements(...sources: string[]) {
  const result = new Map<string, string>();
  for (const source of sources) {
    for (const line of paragraphs(source || "")) {
      const key = identity(line);
      if (!/[\p{L}\p{N}]/u.test(key)) continue;
      if (!result.has(key) || marker.test(line)) result.set(key, line);
    }
  }
  return [...result.values()];
}

// Build comparable rows for the evidence report and remove repeated requirements.
export function requiredRows(job: Data) {
  const full = requirements(job.specialized);
  const extra = requirements(job.required);
  if (!full.length) return extra;
  const rows = new Map(full.map((s) => [identity(s), s]));
  const summary = [...rows.keys()].join("\n");
  for (const line of extra) {
    const key = identity(line);
    const prev = rows.get(key);
    if (prev && marker.test(line) && !marker.test(prev)) rows.set(key, line);
    else if (!prev && !(key.length >= 18 && summary.includes(key)))
      rows.set(key, line);
  }
  return [...rows.values()];
}

const heading = new RegExp(rules.heading, "i");
const benefits = new RegExp(rules.benefits, "i");
const legal = new RegExp(rules.legal, "i");
const administrative = new RegExp(
  "^(?:" + rules.administrative.join("|") + ")",
  "i",
);
// Decide which requirements contribute to the numerical match.
export function scoredRequirement(text: string) {
  const key = identity(text);
  if (heading.test(key)) return false;
  if (
    /\b(?:must have|must possess|years? of experience|specialized experience|security clearance|citizenship)\b/i.test(
      key,
    )
  )
    return true;
  return !(
    administrative.test(key) ||
    (benefits.test(key) && !legal.test(key))
  );
}
// Keep applicant confirmations visible separately from scored evidence gaps.
export function verificationFlags(j: Data) {
  const seen = new Set<string>(),
    flags: string[] = [];
  for (const field of ["citizenship", "clearance", "eligibility"]) {
    const lines = [];
    for (const line of (j[field] || "").split(/\r?\n/)) {
      const key = identity(line);
      if (!key || seen.has(key)) continue;
      if (field === "eligibility" && benefits.test(line) && !legal.test(line))
        continue;
      seen.add(key);
      lines.push(line);
    }
    if (lines.length) flags.push("Confirm " + field + " · " + lines.join("\n"));
  }
  return flags;
}
