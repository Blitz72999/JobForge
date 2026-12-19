// Separate an existing clearance requirement from language about obtaining one later. App uses
// the result for an optional visibility filter.
import type { Data } from "./api";

// Positive evidence of a clearance needed now. A level by itself, a
// background investigation or eligibility to obtain access is insufficient.
const level =
  /\b(?:clearances?|(?:top[ -])?secret|ts\/sci|ts with (?:sci|polygraph)|ts\/poly)\b/i;
const held =
  /\b(?:active|current(?:ly)?|existing|already|valid|at (?:the )?(?:time of )?(?:hire|application|start)|prior to (?:hire|applying|application|start)|on day (?:one|1)|(?:must|required to|shall|need to) (?:have|hold|possess)|must be (?:cleared|in possession))\b/i;
const optional =
  /\b(?:obtain(?:able|ing)?|eligible|eligibility|qualify|sponsor(?:ship)?|can acquire|ability to (?:secure|get)|preferred|desired|optional|a plus|nice to have|not (?:required|necessary|needed)|no (?:\w+ ){0,5}clearance|do(?:es)? not (?:need|require)|without (?:an? )?(?:active |current )?clearance)\b/i;

function requiredLine(line: string) {
  if (optional.test(line)) return false;
  const text = line.replace(
    /\b(?:active duty|current employees?|current status|active directory|active participation|currently seeking)\b/gi,
    "",
  );
  const a = held.exec(text),
    b = level.exec(text);
  return !!a && !!b && Math.abs(a.index - b.index) < 95;
}
// A job gets a new object when the server sends its next version. Reuse
// the check across renders without keeping old descriptions alive.
const clearanceByJob = new WeakMap<Data, boolean>();
export function needsClearance(j: Data) {
  const previous = clearanceByJob.get(j);
  if (previous !== undefined) return previous;
  const needed = scanClearance(j);
  clearanceByJob.set(j, needed);
  return needed;
}
function scanClearance(j: Data) {
  const body = String(j.description || "");
  // Avoid rescanning fragments extracted from a preferred section or from
  // a longer "active OR able to obtain" sentence without the qualifier.
  const extra = [j.title, j.required, j.specialized, j.clearance, j.eligibility]
    .filter(Boolean)
    .join("\n")
    .split("\n")
    .filter(
      (s) =>
        s.trim() &&
        !body.includes(s.trim()) &&
        !j.preferred?.includes(s.trim()),
    );
  let preferred = false;
  for (const line of body.replace(/\s*\n\s*(?=or\b)/gi, " ").split("\n")) {
    if (
      /^\s*(?:preferred|desired|nice to have|bonus points|qualifications we desire|what sets you apart)\b/i.test(
        line,
      )
    )
      preferred = true;
    if (
      /^\s*(?:minimum|required|basic|mandatory|qualifications we require|security clearance|conditions of employment|must have)\b/i.test(
        line,
      )
    )
      preferred = false;
    if (!preferred && check(line)) return true;
  }
  return extra.some(check);
}
function check(text: string) {
  return text
    .replace(/U\.S\./gi, "US")
    .split(/(?:[.!?]\s+|[•;])/)
    .some(requiredLine);
}
