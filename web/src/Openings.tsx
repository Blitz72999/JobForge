// Discovery is a view over stable application IDs. Never combine notes,
// documents or statuses. Keep each existing record in the tracker.
import { issueOf } from "./descriptionQuality";
import type { Job, Data } from "./api";
export const vendor = (job: Data) =>
  String(job.source || "Manual").split(" · ")[0];
const direct = (job: Job) =>
  [
    "Greenhouse",
    "Lever",
    "Ashby",
    "SmartRecruiters",
    "USAJOBS",
    "Company",
    "Workday",
  ].includes(vendor(job));
export const complete = (j: Job) => !!j.description?.trim() && !issueOf(j);
const rank = (j: Job) =>
  Number(complete(j)) * 1e6 +
  Number(direct(j)) * 1e5 +
  (j.description?.length || 0);

// Older JSearch summaries may use different employer or city names.
// Match only a numeric announcement on an official USAJOBS host and
// preserve both original records when the user turns grouping off.
function announcement(job: Job) {
  if (!job.federal || !["JSearch", "USAJOBS"].includes(vendor(job))) return "";
  return (
    /^https?:\/\/(?:www\.)?usajobs\.gov(?::443)?\/job\/(\d+)\/?(?:[?#]|$)/i.exec(
      job.url || "",
    )?.[1] || ""
  );
}

// Bucket strong text matches once per snapshot. Never hide distinct IDs
// from a single board. A later posting on that board is a review signal.
export function linkOpenings(jobs: Job[]) {
  const groups = new Map<string, Job[]>();
  for (const j of jobs) {
    const id = announcement(j);
    const key = id ? "usajobs:" + id : j.openingKey;
    if (!key) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(j);
  }
  const linked = new Map<number, Job>();
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    const dates = group
      .map((j) => Date.parse(j.posted))
      .filter(Number.isFinite);
    const first = dates.length ? Math.min(...dates) : NaN;
    const distinct = new Set(group.map(vendor)).size === group.length;
    const top = group.reduce((a, b) => (rank(a) >= rank(b) ? a : b));
    for (const j of group) {
      const later = Date.parse(j.posted) - first >= 7 * 86400000;
      if (!distinct && !later) continue;
      linked.set(j.id, {
        ...j,
        groupId: distinct ? top.id : undefined,
        related: distinct
          ? group
              .filter((k) => k.id !== j.id)
              .map(({ id, source, url, posted }) => ({
                id,
                source,
                url,
                posted,
              }))
          : [],
        earlierPosting: later
          ? new Date(first).toISOString().slice(0, 10)
          : undefined,
      });
    }
  }
  return jobs.map((j) => linked.get(j.id) || j);
}

// Select the most useful remaining copy after the user's filters. If the
// preferred record is outside the search, keep the next best match visible.
export function collapse(rows: Job[]) {
  const picks = new Map<number, Job>();
  for (const j of rows) {
    const id = j.groupId || j.id;
    const best = picks.get(id);
    if (!best || rank(j) > rank(best)) picks.set(id, j);
  }
  return rows.filter((j) => picks.get(j.groupId || j.id) === j);
}
export function Pay({
  job: j,
  detail = false,
  empty = "Pay unlisted",
}: {
  job: Job;
  detail?: boolean;
  empty?: string;
}) {
  const pay = j.annualPay;
  const usd = (n: number) => "$" + n.toLocaleString("en-US");
  const show = pay && pay.unit !== "year";
  return (
    <>
      {j.salary || empty}
      {show && (
        <small className="annualPay">
          ≈ {usd(pay.low)}
          {pay.high !== pay.low ? " – " + usd(pay.high) : ""} / yr
          {detail &&
            " · " +
              pay.factor.toLocaleString("en-US") +
              " " +
              (pay.unit === "biweekly" ? "two-week periods" : pay.unit + "s") +
              " per year at full time"}
        </small>
      )}
    </>
  );
}
export function Signals({ job: j }: { job: Job }) {
  const count = 1 + (j.copies?.length || 0) + (j.related?.length || 0);
  return (
    <>
      {count > 1 && (
        <span className="descriptionStatus full">{count} listings</span>
      )}
      {(j.earlierPosting || j.reposts?.length > 0) && (
        <span className="descriptionStatus review">Possible repost</span>
      )}
    </>
  );
}
export function Sources({
  job: j,
  open,
}: {
  job: Job;
  open: (id: number) => void;
}) {
  const copies = [j, ...(j.copies || []), ...(j.related || [])];
  const earlier = j.earlierPosting || j.reposts?.[0]?.before;
  if (copies.length === 1 && !earlier) return null;
  return (
    <details className="inset">
      <summary>
        {copies.length} listing{copies.length === 1 ? "" : "s"}
        {earlier ? " · Possible repost" : ""}
      </summary>
      {earlier && (
        <p>
          A similar listing was dated {earlier}. A new date can also reflect a
          correction. Check the requisition before applying again.
        </p>
      )}
      {j.reposts?.map((r: Data, i: number) => (
        <small key={i}>
          {r.source} · {r.before} → {r.after}
        </small>
      ))}
      {j.descriptionSource && <p>Description from {j.descriptionSource}</p>}
      {copies.map((c, i) => (
        <p key={i}>
          {c.url && /^https?:\/\//i.test(c.url) ? (
            <a href={c.url} target="_blank" rel="noreferrer">
              {c.source} ↗
            </a>
          ) : (
            c.source
          )}{" "}
          {c.posted} {c.requisition} {c.salary}{" "}
          {c.unconfirmed && " · Verify this match"}{" "}
          {c.id && c.id !== j.id && (
            <button className="link" onClick={() => open(c.id)}>
              Review saved copy
            </button>
          )}
        </p>
      ))}
    </details>
  );
}
