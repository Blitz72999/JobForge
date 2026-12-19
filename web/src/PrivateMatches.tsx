// Audit stored rows before cross-site grouping so one website's richer
// duplicate cannot hide another website's incomplete description.
import { issueOf } from "./descriptionQuality";
import { useMemo, useState } from "react";
import type { Job } from "./api";

function website(j: Job) {
  try {
    const host = new URL(j.url).hostname.toLowerCase().replace(/^www\./, "");
    if (host) return host;
  } catch {
    // Imported jobs may have no usable destination. Show publisher only.
  }
  return "No domain · " + (j.source.split(" · ")[1] || j.source || "Unknown");
}

function criteria(job: Job) {
  return Object.keys(job.report?.scores ?? {});
}
function preferencesOnly(job: Job) {
  const keys = criteria(job);
  return (
    keys.length > 0 &&
    keys.every((key) => key === "Salary" || key === "Location")
  );
}

// These labels describe the calculation. A missing score does not prove
// that the employer supplied no requirements or that the text was cut off.
export function scoreWarning(job: Job) {
  if (job.federal || (job.report?.rawScore ?? job.report?.score) !== 100)
    return "";
  if (preferencesOnly(job)) return "Pay/location only";
  if (!job.description?.trim()) return "No description";
  if (issueOf(job)) return "Partial text";
  return job.report?.scores?.Required == null ? "No requirements scored" : "";
}

function summarize(jobs: Job[]) {
  const sites = new Map<string, { site: string; total: number; hits: Job[] }>();
  let count = 0,
    partial = 0,
    preferences = 0,
    missing = 0;
  for (const job of jobs) {
    if (job.sample || job.federal || job.sector === "Federal") continue;
    const site = website(job);
    let row = sites.get(site);
    if (!row) {
      row = { site, total: 0, hits: [] };
      sites.set(site, row);
    }
    row.total++;
    if ((job.report?.rawScore ?? job.report?.score) !== 100) continue;
    row.hits.push(job);
    count++;
    if (issueOf(job)) partial++;
    if (preferencesOnly(job)) preferences++;
    if (job.report?.scores?.Required == null) missing++;
  }
  return {
    count,
    partial,
    preferences,
    missing,
    rows: [...sites.values()]
      .filter((r) => r.hits.length)
      .sort(
        (a, b) => b.hits.length - a.hits.length || a.site.localeCompare(b.site),
      ),
  };
}

export function PrivateMatches({
  jobs,
  open,
}: {
  jobs: Job[];
  open: (id: number) => void;
}) {
  const stats = useMemo(() => summarize(jobs), [jobs]);
  const [site, select] = useState("");
  const [page, move] = useState(0);
  const chosen = stats.rows.find((r) => r.site === site);
  const start = chosen
    ? Math.min(page, Math.floor((chosen.hits.length - 1) / 10)) * 10
    : 0;
  return (
    <section className="card pane">
      <h2>Private jobs with a raw score of 100% by website</h2>
      <p>
        All saved private listings before filters and duplicate grouping. Each
        listing counts once under its application link’s domain. The publisher
        is used if the link is missing.
      </p>
      {stats.count ? (
        <>
          <p>
            <strong className="mint">
              {stats.count.toLocaleString()} raw scores of 100%
            </strong>{" "}
            · {stats.partial.toLocaleString()} flagged descriptions ·{" "}
            {stats.missing.toLocaleString()} without scored requirements ·{" "}
            {stats.preferences.toLocaleString()} based on pay or location alone.
            Counts overlap.
          </p>
          <p>
            Choose a website to inspect the jobs and scoring criteria. Short
            text (under 500 characters) can indicate an incomplete posting. A
            raw score includes estimates withheld from recommendations because
            of missing text or pay and location alone.
          </p>
          <div className="sourceTable">
            <table aria-label="Private matches by website">
              <thead>
                <tr>
                  <th>Website</th>
                  <th>Listings</th>
                  <th>Raw 100%</th>
                  <th>Short or empty at 100%</th>
                  <th>No requirements scored at 100%</th>
                  <th>Pay/location only at 100%</th>
                </tr>
              </thead>
              <tbody>
                {stats.rows.map(({ site: name, total, hits }) => (
                  <tr key={name}>
                    <th>
                      <button
                        className="link"
                        aria-pressed={name === site}
                        onClick={() => {
                          select(name === site ? "" : name);
                          move(0);
                        }}
                      >
                        {name}
                      </button>
                    </th>
                    <td>{total.toLocaleString()}</td>
                    <td className="mint">{hits.length.toLocaleString()}</td>
                    <td>
                      {
                        hits.filter(
                          (j) => (j.description || "").trim().length < 500,
                        ).length
                      }
                    </td>
                    <td>
                      {
                        hits.filter((j) => j.report?.scores?.Required == null)
                          .length
                      }
                    </td>
                    <td>{hits.filter(preferencesOnly).length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {chosen && (
            <div className="inset" aria-live="polite">
              <div className="between">
                <strong>
                  {site} · {start + 1}–
                  {Math.min(start + 10, chosen.hits.length)} of{" "}
                  {chosen.hits.length}
                </strong>
                <button className="link" onClick={() => select("")}>
                  Close details
                </button>
              </div>
              {chosen.hits.slice(start, start + 10).map((job) => (
                <p key={job.id}>
                  <button className="link" onClick={() => open(job.id)}>
                    {job.title} · {job.company}
                  </button>
                  <br />
                  {job.source} ·{" "}
                  {(job.description || "").trim().length.toLocaleString()}{" "}
                  characters · Scored on{" "}
                  {criteria(job).join(", ") || "unknown criteria"}
                </p>
              ))}
              {chosen.hits.length > 10 && (
                <div className="toolbar">
                  <button
                    className="btn"
                    disabled={!start}
                    onClick={() => move(start / 10 - 1)}
                  >
                    Previous
                  </button>
                  <button
                    className="btn"
                    disabled={start + 10 >= chosen.hits.length}
                    onClick={() => move(start / 10 + 1)}
                  >
                    Next
                  </button>
                </div>
              )}
            </div>
          )}
        </>
      ) : (
        <p>No private listings currently score 100%.</p>
      )}
    </section>
  );
}

// Keep the prior score available for finding likely false positives. A
// recovered posting leaves this audit automatically on the next sync.
export function DescriptionReview({
  jobs,
  open,
}: {
  jobs: Job[];
  open: (id: number) => void;
}) {
  const [domain, setDomain] = useState("");
  const [page, move] = useState(0);
  const { list, sites } = useMemo(() => {
    const sites = new Map<string, number>();
    const list = jobs.filter(
      (j) =>
        !j.sample &&
        j.source?.split(" · ")[0] !== "Adzuna" &&
        j.report?.rawScore > 75 &&
        issueOf(j),
    );
    for (const j of list)
      sites.set(website(j), (sites.get(website(j)) || 0) + 1);
    return {
      list,
      sites: [...sites].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])),
    };
  }, [jobs]);
  const active = sites.some(([site]) => domain === site) ? domain : "";
  const shown = active ? list.filter((j) => website(j) === active) : list;
  const start =
    Math.min(page, Math.max(0, Math.ceil(shown.length / 10) - 1)) * 10;
  return (
    <section className="card pane">
      <details>
        <summary>
          Check descriptions · {list.length} above 75% before review
        </summary>
        <p>
          All saved jobs except Adzuna. These raw scores can reflect missing
          requirements or pay and location alone. Open a job to review the text
          and available recovery options.
        </p>
        {!!list.length && (
          <>
            <label>
              Posting website
              <select
                value={active}
                onChange={(e) => {
                  setDomain(e.target.value);
                  move(0);
                }}
              >
                <option value="">All websites ({list.length})</option>
                {sites.map(([site, count]) => (
                  <option key={site} value={site}>
                    {site} ({count})
                  </option>
                ))}
              </select>
            </label>
            {shown.slice(start, start + 10).map((j) => (
              <div key={j.id} className="inset">
                <button className="link" onClick={() => open(j.id)}>
                  {j.title} · {j.company}
                </button>
                <p>
                  {website(j)} ·{" "}
                  {preferencesOnly(j)
                    ? "Pay/location only"
                    : "Raw overlap " + j.report?.rawScore + "%"}{" "}
                  · {issueOf(j)}
                </p>
              </div>
            ))}
            {shown.length > 10 && (
              <div className="toolbar">
                <button
                  className="btn"
                  disabled={!start}
                  onClick={() => move(start / 10 - 1)}
                >
                  Previous
                </button>
                <small>
                  {start + 1}–{Math.min(start + 10, shown.length)} of{" "}
                  {shown.length}
                </small>
                <button
                  className="btn"
                  disabled={start + 10 >= shown.length}
                  onClick={() => move(start / 10 + 1)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        )}
      </details>
    </section>
  );
}
