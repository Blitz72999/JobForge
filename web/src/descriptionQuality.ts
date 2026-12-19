// Browser-only scoring uses the desktop's shared patterns. Desktop rows
// already carry the assessment, so list rendering avoids rescanning text.
import patterns from "../../server/description_rules.json";
import type { Job } from "./api";
const rules = Object.fromEntries(
  Object.entries(patterns).map(([key, expr]) => [key, new RegExp(expr, "i")]),
);
export function issueOf(j: Job): string {
  if (typeof j.descriptionIssue === "string") return j.descriptionIssue;
  const source = j.source || "Manual",
    text = (j.description || "").trim();
  if (source === "Adzuna" && !j.fullDescription)
    return "Adzuna supplied an excerpt.";
  if (!text)
    return source === "Manual" && (j.skills || j.required || j.specialized)
      ? ""
      : "The posting has no description.";
  if (rules.training.test(text))
    return "This appears to advertise training rather than employment.";
  if (
    rules.ending.test(text.slice(-200)) ||
    rules.teaser.test(text.slice(0, 1200))
  )
    return "The description appears to stop early or direct you to another page.";
  if (source.startsWith("JSearch") && j.sector === "Federal" && !j.specialized)
    return "Check the full announcement in Federal Jobs.";
  if (text.length > 1600) return "";
  const criteria = rules.requirements.test(text),
    duties = rules.duties.test(text);
  if (
    source.startsWith("JSearch") &&
    (text.length < 220 ||
      (text.length < 700 && !text.includes("\n") && rules.summary.test(text)))
  )
    return "Only a brief search excerpt is available.";
  if (criteria && duties) return "";
  if (text.length <= 500 && (!criteria || rules.summary.test(text)))
    return "Only a short description or summary is available.";
  if (text.length < 1000 && rules.summary.test(text))
    return "This looks like a condensed posting.";
  if (
    !criteria &&
    (rules.syndicated.test(source + " " + j.url) ||
      (text.length < 1000 && duties))
  )
    return "The posting may omit the qualifications section.";
  return "";
}
