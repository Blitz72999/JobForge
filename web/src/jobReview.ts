// Re-evaluate imported jobs in browser storage. Distinguish manual edits from inferred values
// when refreshing missing or existing fields.
import { type Job, type Data, type State } from "./api";
import { suggestFields } from "./suggestFields";
import { normalize } from "./localMatch";

const suggested = [
  "category",
  "level",
  "appointment",
  "relocation",
  "telework",
  "travel",
];
const derived = [
  ...suggested,
  "skills",
  "experience",
  "education",
  "preferred",
  "required",
  "specialized",
  "eligibility",
  "clearance",
  "citizenship",
  "grade",
  "series",
  "employment",
  "schedule",
  "mode",
  "salary",
  "deadline",
];
const missing = (value?: string) =>
  !value || /^(n\/?a|unknown|unlisted|not listed|)$/i.test(value.trim());

export function manualFields(j: Job): string[] {
  return (
    j.manualFields ??
    Object.keys(j.original || {}).filter((k) => j.original[k] !== j[k])
  );
}

// Use the same classification rules as the field editor. Display defaults are
// not evidence, particularly "Not required" for unspecified travel.
export function suggestions(job: Job, all: boolean) {
  const raw = { ...job, ...job.originals } as Job;
  const input = { ...raw };
  for (const k of suggested) input[k] = "";
  if (all) {
    // A stale experience sentence must not outrank the stored description.
    const locked = new Set([...(raw.sourceFields ?? []), ...manualFields(raw)]);
    for (const key of ["experience", "required", "preferred", "specialized"]) {
      if (!locked.has(key) && raw.description) input[key] = "";
    }
  }
  const found = suggestFields(input);
  const result: Data = {};
  for (const k of suggested) {
    if (!all && !missing(raw[k])) continue;
    if (k === "travel" && found.assumedTravel) continue;
    if (!missing(found[k])) result[k] = found[k];
  }
  return result;
}

// Generate a preview of affected fields and apply the requested level of review to local
// records.
export function reviewLocal(j: Job, all: boolean) {
  const edits = manualFields(j);
  const locked = j.sourceFields ?? [
    "salary",
    "employment",
    "mode",
    "schedule",
    "deadline",
    "required",
  ];
  const refresh = derived.filter(
    (k) =>
      !edits.includes(k) && (missing(j[k]) || (all && !locked.includes(k))),
  );
  const input: Data = { ...j };
  for (const k of refresh) input[k] = "";
  const parsed = normalize(input);
  const found: Data = { ...parsed, ...suggestions(parsed as Job, true) };
  const changes = refresh.filter(
    (k) => !missing(found[k]) && j[k]?.toLowerCase() !== found[k].toLowerCase(),
  );
  if (!changes.length) return false;
  j.manualFields = edits;
  for (const k of changes) j[k] = found[k];
  if (!j.sector) j.federal = !!(j.grade || j.series || j.source === "USAJOBS");
  return true;
}

// Count what a reset would affect before the user commits to it.
export function resetPreview(state: State) {
  const linked = new Set(
    [...state.answers, ...(state.revisions || [])].map((r) => r.job),
  );
  const remove = state.jobs.filter(
    (j) =>
      !(
        j.manualEntry ??
        (!j.requisition ||
          !["Greenhouse", "Lever", "Ashby", "SmartRecruiters"].includes(
            j.source,
          ))
      ) &&
      j.status === "Discovered" &&
      !linked.has(j.id) &&
      !j.saved &&
      !j.original &&
      !j.manualFields?.length &&
      !j.notes &&
      !j.applied &&
      !j.followup &&
      !j.submitted &&
      !j.answers.length &&
      !j.history.length &&
      !Object.keys(j.drafts).length,
  );
  return {
    remove: remove.length,
    kept: state.jobs.length - remove.length,
    token: JSON.stringify(remove.map((j) => [j.id, j.stamp])),
    ids: new Set(remove.map((j) => j.id)),
  };
}
