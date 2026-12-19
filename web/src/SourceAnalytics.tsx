// Source Analytics reads only local records and provider reservation totals.
// Credit the earliest retained import once and count repeats separately,
// even if a richer copy is selected for display in discovery.
import { useEffect, useState, useMemo } from "react";
import { type Job, type Data, type State, type Run, request, day } from "./api";
import { PrivateMatches, DescriptionReview } from "./PrivateMatches";
import { vendor, complete } from "./Openings";
const providers = ["JSearch", "Adzuna"];
const num = (n: number) => n.toLocaleString("en-US");
const rate = (n: number, d: number) =>
  d ? Math.round((n / d) * 100) + "%" : "—";
function metrics(source: string) {
  return {
    source,
    total: 0,
    full: 0,
    matches: 0,
    applied: 0,
    interviews: 0,
    seen: 0,
    added: 0,
  };
}
type Row = ReturnType<typeof metrics>;
function record(row: Row, j: Job, threshold: number) {
  row.total++;
  if (complete(j)) {
    row.full++;
    if (j.report?.score != null && j.report.score >= threshold) row.matches++;
  }
  const stages = [j.status, ...j.history.map((h) => h.status)];
  if (j.applied || stages.includes("Applied")) {
    row.applied++;
    if (stages.includes("Interviewing")) row.interviews++;
  }
}
function summary(jobs: Job[], threshold: number, data: Data) {
  const sources = new Map<string, Row>(),
    queries = new Map<string, Row>();
  function get(table: Map<string, Row>, key: string) {
    if (!table.has(key)) table.set(key, metrics(key));
    return table.get(key)!;
  }
  providers.forEach((name) => get(sources, name));
  const imported = new Set<number>();
  const recent: Row[] = [];
  for (const j of [...jobs].sort((a, b) => a.id - b.id)) {
    if (j.sample || imported.has(j.groupId || j.id)) continue;
    imported.add(j.groupId || j.id);
    const name = vendor(j);
    record(get(sources, name), j, threshold);
    if (day(new Date(j.stamp)) >= data.start) {
      let group = recent.find((r) => r.source === name);
      if (!group) {
        group = metrics(name);
        recent.push(group);
      }
      record(group, j, threshold);
      if (j.discoveryTerm)
        record(get(queries, name + " · " + j.discoveryTerm), j, threshold);
    }
  }
  for (const run of data.runs) {
    for (const [term, bucket] of Object.entries<Data>(run.terms)) {
      const rows = [get(sources, run.provider)];
      if (term) rows.push(get(queries, run.provider + " · " + term));
      for (const row of rows) {
        row.seen += bucket.seen;
        row.added += bucket.added;
      }
    }
  }
  return {
    sources: [...sources.values()].sort((a, b) => b.total - a.total),
    recent,
    queries: [...queries.values()].sort(
      (a, b) => b.matches - a.matches || b.added - a.added,
    ),
  };
}

export function SourceAnalytics({
  state,
  run,
  open,
}: {
  state: State;
  run: Run;
  open: (id: number) => void;
}) {
  const [data, setData] = useState<Data>();
  const [error, fail] = useState(false);
  const [costs, edit] = useState<Data>({});
  useEffect(() => {
    let current = true;
    request("source-analytics")
      .then((result) => {
        if (current) setData(result);
      })
      .catch(() => {
        if (current) fail(true);
      });
    return () => {
      current = false;
    };
  }, [state.jobVersion]);
  const stats = useMemo(
    () => data && summary(state.jobs, state.settings.threshold, data),
    [state, data],
  );
  if (error)
    return (
      <p role="alert">
        Could not load source activity. Reopen Source Analytics to retry.
      </p>
    );
  if (!data || !stats) return <p>Reading local source activity…</p>;
  const settings: Data = { ...state.settings, ...costs };
  return (
    <div className="sourceView">
      <section className="card pane">
        <h2>Where your jobs come from</h2>
        <p>
          Current library · Each opening is credited to its first retained
          source. Full means the text passed automated checks. A posting can
          still omit details. Matches meet your {settings.threshold}% threshold,
          including past applications.
        </p>
        <div className="sourceTable">
          <table>
            <thead>
              <tr>
                {[
                  "Source",
                  "Openings",
                  "Full",
                  "Matches",
                  "Applied",
                  "Interviewed",
                  "Interview rate",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {stats.sources.map((r) => (
                <tr key={r.source}>
                  <th>{r.source}</th>
                  <td>{num(r.total)}</td>
                  <td>
                    {num(r.full)} <small>{rate(r.full, r.total)}</small>
                    <progress
                      max={r.total || 1}
                      value={r.full}
                      aria-label={r.source + " description coverage"}
                    />
                  </td>
                  <td className="mint">{num(r.matches)}</td>
                  <td>{num(r.applied)}</td>
                  <td>{num(r.interviews)}</td>
                  <td>{rate(r.interviews, r.applied)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!stats.sources.some((r) => r.total) && (
          <p>Refresh feeds or add a job to start tracking results.</p>
        )}
      </section>
      <DescriptionReview jobs={state.jobs} open={open} />
      <PrivateMatches jobs={state.jobs} open={open} />
      <section className="card pane">
        <h2>Search value · Last 31 days</h2>
        <p>
          Since {data.start}. Estimates divide your saved monthly price by
          retained jobs imported in this period. Reservations include tests and
          failed calls. Provider billing can differ.
        </p>
        <div className="sourcePlans">
          {providers.map((name) => {
            const usage = data.usage[name];
            const r =
              stats.recent.find((r) => r.source === name) || metrics(name);
            const currency = settings[name + "Currency"] || "USD";
            const cost = state.settings[name + "Cost"];
            const money = (n: number) =>
              n && cost
                ? new Intl.NumberFormat("en-US", {
                    style: "currency",
                    currency: state.settings[name + "Currency"],
                  }).format(cost / n)
                : "—";
            return (
              <section className="inset" key={name}>
                <h3>{name}</h3>
                <p>
                  <strong className="mint">{num(usage.period)}</strong>{" "}
                  {name === "JSearch" ? "credits" : "requests"} reserved ·{" "}
                  {r.total} new openings
                </p>
                {(
                  [
                    ["Per opening", r.total],
                    ["Per full description", r.full],
                    ["Per match", r.matches],
                  ] as const
                ).map(([title, n]) => (
                  <p key={title} className="between">
                    <span>
                      {title} · {n}
                    </span>
                    <b>{money(n)}</b>
                  </p>
                ))}
                <div className="toolbar">
                  <label>
                    Monthly price
                    <input
                      aria-label={name + " monthly price"}
                      type="number"
                      min={0}
                      max={100000}
                      step="0.01"
                      placeholder="Optional"
                      value={
                        costs[name + "Cost"] ??
                        (state.settings[name + "Cost"] || "")
                      }
                      onChange={(e) =>
                        edit({ ...costs, [name + "Cost"]: e.target.value })
                      }
                    />
                  </label>
                  <label>
                    Currency
                    <select
                      aria-label={name + " currency"}
                      value={currency}
                      onChange={(e) =>
                        edit({ ...costs, [name + "Currency"]: e.target.value })
                      }
                    >
                      {["USD", "GBP", "EUR"].map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                </div>
              </section>
            );
          })}
        </div>
        <button
          className="btn primary"
          disabled={!Object.keys(costs).length}
          onClick={() =>
            run(
              () =>
                request("settings", {
                  ...settings,
                  JSearchCost: Number(settings.JSearchCost),
                  AdzunaCost: Number(settings.AdzunaCost),
                }),
              "Price estimates saved locally",
            )
          }
        >
          Save prices
        </button>
        <p>
          Zero or blank hides cost estimates. Saving a price never changes your
          subscription or triggers a search.
        </p>
      </section>
      <section className="card pane">
        <h2>Search yield · Last 31 days</h2>
        <p>
          Tracking starts with this update. Counts include IT results checked
          against your library after each provider batch. Repeats include
          listings already imported. A search term gets credit on first import.
        </p>
        <div className="sourceTable">
          <table>
            <thead>
              <tr>
                {[
                  "Source or search",
                  "Checked",
                  "New",
                  "Repeats",
                  "Repeat rate",
                  "Retained matches",
                ].map((s) => (
                  <th key={s}>{s}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...stats.sources.filter((r) => r.seen), ...stats.queries].map(
                (r) => (
                  <tr key={r.source}>
                    <th>{r.source}</th>
                    <td>{num(r.seen)}</td>
                    <td>{num(r.added)}</td>
                    <td>{num(r.seen - r.added)}</td>
                    <td>{rate(r.seen - r.added, r.seen)}</td>
                    <td>
                      {r.source.includes(" · ")
                        ? r.matches
                        : stats.recent.find((x) => x.source === r.source)
                            ?.matches || 0}
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
        {!stats.sources.some((r) => r.seen) && (
          <p>Your next feed refresh will populate this table.</p>
        )}
      </section>
    </div>
  );
}
