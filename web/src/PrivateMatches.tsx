// Audit stored rows before cross-site grouping so one website's richer
// duplicate cannot hide another website's incomplete description.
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
  if (job.federal || job.report?.score !== 100) return "";
  if (preferencesOnly(job)) return "Pay/location only";
  if (!job.description?.trim()) return "No description";
  if (job.source === "Adzuna" && !job.fullDescription) return "Partial text";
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
    if (job.report?.score !== 100) continue;
    row.hits.push(job);
    count++;
    if (job.source === "Adzuna" && !job.fullDescription) partial++;
    if (preferencesOnly(job)) preferences++;
    if (job.report.scores?.Required == null) missing++;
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
      <h2>Private jobs scoring 100% by website</h2>
      <p>
        All saved private listings before filters and duplicate grouping. Each
        listing counts once under its application link’s domain. The publisher
        is used if the link is missing.
      </p>
      {stats.count ? (
        <>
          <p>
            <strong className="mint">
              {stats.count.toLocaleString()} perfect scores
            </strong>{" "}
            · {stats.partial.toLocaleString()} partial Adzuna descriptions ·{" "}
            {stats.missing.toLocaleString()} without scored requirements ·{" "}
            {stats.preferences.toLocaleString()} based on pay or location alone.
            Counts overlap.
          </p>
          <p>
            Choose a website to inspect the jobs and scoring criteria. Short
            text (under 500 characters) can indicate an incomplete posting. A
            100% score covers only the criteria JobForge could score.
          </p>
          <div className="sourceTable">
            <table aria-label="Private matches by website">
              <thead>
                <tr>
                  <th>Website</th>
                  <th>Listings</th>
                  <th>100% matches</th>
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
