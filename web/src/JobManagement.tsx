// Settings uses this panel to re-evaluate extracted fields or reset job data. Show the scope of
// each operation and refresh after it succeeds.
import { useEffect, useState } from "react";
import { hosted, request, type Job, type Run, type Data } from "./api";
import { suggestions } from "./jobReview";

// Load long employer alternatives only when requested. Location choices start
// empty because one excerpt can be advertised in several different cities.
function GroupReview({ run }: { run: Run }) {
  const [groups, setGroups] = useState<Data[]>();
  const [token, setToken] = useState("");
  const [ids, setIds] = useState<number[]>([]);
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const group = groups?.find((g) => g.token === token);
  const option = group?.options.find((o: Data) => o.url === url);
  function change(value: string) {
    setToken(value);
    setIds([]);
    setUrl("");
    setText("");
  }
  async function load() {
    setBusy(true);
    const result = await run(
      () => request("job-management/description-groups"),
      "",
      false,
    );
    if (result) {
      setGroups(result);
      change(result[0]?.token || "");
    }
    setBusy(false);
  }
  async function apply() {
    setBusy(true);
    const saved = await run(
      () =>
        request("job-management/description-groups", {
          token,
          ids,
          url,
          description: option?.description || text,
        }),
      "Reviewed descriptions saved and matches refreshed.",
    );
    if (saved) {
      setGroups(undefined);
      change("");
    }
    setBusy(false);
  }
  return (
    <div className="groupReview">
      <button className="btn" disabled={busy} onClick={load}>
        {groups ? "Refresh review groups" : "Review possible matches"}
      </button>
      {groups?.length === 0 && (
        <p>No duplicate excerpts or employer alternatives to review.</p>
      )}
      {group && (
        <>
          <label>
            Posting group
            <select value={token} onChange={(e) => change(e.target.value)}>
              {groups?.map((g) => (
                <option value={g.token} key={g.token}>
                  {g.company} · {g.title} ({g.jobs.length}) ·{" "}
                  {g.jobs[0].location}
                </option>
              ))}
            </select>
          </label>
          <p>{group.excerpt}</p>
          <label>
            Full description source
            <select
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                setIds([]);
              }}
            >
              <option value="">Paste once for selected locations</option>
              {group.options.map((o: Data) => (
                <option key={o.url} value={o.url}>
                  {o.title} · {o.locations.join(" / ")} · {o.requisition}
                </option>
              ))}
            </select>
          </label>
          {option ? (
            <>
              <a href={option.url} target="_blank" rel="noreferrer">
                Check employer posting ↗
              </a>
              <p className="employerText">{option.description}</p>
            </>
          ) : (
            <textarea
              aria-label="Shared full description"
              placeholder="Paste the complete posting here"
              value={text}
              maxLength={48000}
              onChange={(e) => {
                setText(e.target.value);
                setIds([]);
              }}
            />
          )}
          <p>
            Verify the employer, duties and location. Select only listings for
            the same opening. This replaces the selected excerpts and
            recalculates matches. Saved drafts stay unchanged.
          </p>
          <div className="groupChoices">
            {group.jobs.map((j: Data) => (
              <label key={j.id}>
                <input
                  type="checkbox"
                  checked={ids.includes(j.id)}
                  onChange={(e) =>
                    setIds(
                      e.target.checked
                        ? [...ids, j.id]
                        : ids.filter((id) => id !== j.id),
                    )
                  }
                />
                {j.location || "Unknown location"} · #{j.id}
              </label>
            ))}
          </div>
          <button
            className="btn primary"
            disabled={
              busy ||
              !ids.length ||
              ids.length > 500 ||
              (option?.description || text).trim().length <=
                group.excerpt.length
            }
            onClick={apply}
          >
            Confirm and update selected ({ids.length})
          </button>
        </>
      )}
    </div>
  );
}

// Counters refer to current jobs. Performance counts are cumulative and can
// include several source checks for the same posting during a single attempt.
const issueLabels: Record<string, string> = {
  retry: "Retry scheduled",
  deferred: "Source cooldown",
  restricted: "Access restricted",
  missing: "Page unavailable",
  waitingSource: "Awaiting another source",
  review: "Needs review",
  unavailable: "Attempts exhausted",
};

function IssueList({
  state,
  reason,
  onClose,
  version,
}: {
  state: string;
  reason: string;
  onClose: () => void;
  version: Data;
}) {
  const [page, move] = useState(1);
  const [result, setResult] = useState<Data>();
  const [failed, error] = useState(false);
  // Request one compact page only when the user opens a category. Recheck
  // it alongside the dashboard and discard stale responses on navigation.
  useEffect(() => {
    let live = true;
    const query = new URLSearchParams({ state, reason, page: String(page) });
    request("job-management/description-issues?" + query)
      .then((data) => {
        if (!live) return;
        if (!data.items.length && page > 1) move(1);
        else setResult(data);
        error(false);
      })
      .catch(() => {
        if (live) error(true);
      });
    return () => {
      live = false;
    };
  }, [state, reason, page, version]);
  return (
    <section className="checkIssues" aria-label="Enrichment details">
      <div className="between">
        <strong>
          {reason || issueLabels[state]} {result && "(" + result.total + ")"}
        </strong>
        <button className="link" onClick={onClose}>
          Close details
        </button>
      </div>
      {failed ? (
        <p>Details unavailable. Retrying…</p>
      ) : !result ? (
        <p>Loading details…</p>
      ) : !result.total ? (
        <p>No current jobs in this group.</p>
      ) : (
        <>
          {result.items.map((job: Data) => (
            <article key={job.id}>
              <div>
                <strong>{job.title}</strong>
                <br />
                {job.company} · {job.location}
              </div>
              <div>
                {job.source}
                <br />
                {job.reason}
              </div>
              <div>
                Attempts · {job.attempts}
                <br />
                {job.after
                  ? "Next check after " +
                    new Date(job.after * 1000).toLocaleString()
                  : issueLabels[job.state]}
              </div>
            </article>
          ))}
          {result.total > 25 && (
            <div className="toolbar">
              <button
                className="btn"
                disabled={page === 1}
                onClick={() => move(page - 1)}
              >
                Previous
              </button>
              Page {page} of {Math.ceil(result.total / 25)}
              <button
                className="btn"
                disabled={page * 25 >= result.total}
                onClick={() => move(page + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

// Poll counts only while this panel is mounted. A full workspace reload on
// every poll could interrupt unsaved settings elsewhere on the page.
function EmployerChecks({ run, jobs }: { run: Run; jobs: Job[] }) {
  const [data, setData] = useState<Data>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  // Keep edits separate from the ten-second queue status refresh.
  const [details, inspect] = useState<{ state: string; reason: string }>();
  const [draftLimit, editLimit] = useState<string>();
  useEffect(() => {
    let live = true;
    async function refresh() {
      try {
        const result = await request("job-management/descriptions");
        if (live) {
          setData(result);
          setFailed(false);
        }
      } catch {
        if (live) setFailed(true);
      }
    }
    refresh();
    const timer = setInterval(() => {
      if (!document.hidden) refresh();
    }, 10000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [jobs, busy]);
  if (!data)
    return failed ? <p>Employer check status unavailable. Retrying…</p> : null;
  if (!data.available) return null;
  const { paused, counts } = data;
  const limit = Number(draftLimit ?? data.limit);
  async function saveLimit() {
    setBusy(true);
    const result = await run(
      () => request("job-management/descriptions/limit", { limit }),
      "",
      false,
    );
    if (result) {
      setData((prev) => ({ ...prev, limit: result.limit }));
      editLimit(undefined);
    }
    setNotice(result?.message || "");
    setBusy(false);
  }
  async function control(action: string) {
    setBusy(true);
    const result = await run(
      () => request("job-management/descriptions/" + action, {}),
      "",
      action === "run",
    );
    setNotice(result?.message || "");
    setBusy(false);
  }
  return (
    <div className="employerChecks">
      <h3>Adzuna description enrichment</h3>
      <p>
        Background checks are <strong>{paused ? "paused" : "on"}</strong>.{" "}
        {data.checked} of {data.limit} job checks used in the last hour. No paid
        API requests.
      </p>
      {/* The hourly allowance is a ceiling. Board access depends on the employer. */}
      {!paused && data.checked < data.limit && (
        <p>
          {counts.processing
            ? `${counts.processing} checks in progress.`
            : data.searchBusy
              ? "Waiting for the feed refresh to finish."
              : counts.waiting
                ? `${counts.waiting} jobs ready for upcoming batches.`
                : counts.deferred
                  ? `No checks ready. ${counts.deferred} jobs are waiting for site cooldowns. Other job boards can only check employers linked to them.`
                  : "No background checks are due."}
        </p>
      )}
      {!!data.onlyPublic && !paused && (
        <p className="hint">
          {data.onlyPublic} waiting jobs have only an Adzuna page available.
          {data.health?.some(
            (site: Data) =>
              site.host === "www.adzuna.com" &&
              site.remaining &&
              site.reason === "HTTP 403",
          ) &&
            " Adzuna denied public page access (HTTP 403). Increasing the hourly limit won’t restore access. Feed searches and saved job comparisons can still supply employer matches."}
        </p>
      )}
      <progress
        aria-label="Hourly employer checks"
        value={data.checked}
        max={data.limit}
      />
      <div className="toolbar">
        <label>
          Background checks per hour
          <input
            type="number"
            min={1}
            max={data.maximum}
            step={1}
            disabled={busy}
            value={draftLimit ?? String(data.limit)}
            onChange={(e) => editLimit(e.target.value)}
          />
        </label>
        <button
          className="btn"
          disabled={
            busy ||
            !Number.isInteger(limit) ||
            limit < 1 ||
            limit > data.maximum ||
            limit === data.limit
          }
          onClick={saveLimit}
        >
          Save hourly limit
        </button>
      </div>
      <p className="hint">
        Enter 1–{data.maximum.toLocaleString()}. Saving keeps checks from the
        past 60 minutes. Each site’s request limits still apply.
      </p>
      {data.checked >= data.limit && (
        <p>
          Hourly limit reached. New checks wait until earlier checks leave the
          rolling hour.
        </p>
      )}
      <dl>
        {Object.entries({
          complete: "Full descriptions",
          partial: "Partial descriptions",
          withOptions: "With review options",
          waiting: "Queued",
          processing: "Checking now",
          ...issueLabels,
          unsupported: "Local sources only",
          protected: "Protected or expired",
        }).map(([key, label]) => (
          <div key={key}>
            <dt>
              {issueLabels[key] ? (
                <button
                  className="link"
                  aria-pressed={details?.state === key}
                  onClick={() => inspect({ state: key, reason: "" })}
                >
                  {label}
                </button>
              ) : (
                label
              )}
            </dt>
            <dd>{counts[key] ?? data[key] ?? 0}</dd>
          </div>
        ))}
      </dl>
      <details
        className="checkReasons"
        open={Object.keys(data.reasons).length > 0}
      >
        <summary>Reasons for incomplete checks</summary>
        <p className="hint">
          Select a reason or a queue status to inspect jobs. Earlier checks may
          lack an HTTP code or source.
        </p>
        {Object.entries(data.reasons).map(([reason, n]) => (
          <button
            key={reason}
            className="link"
            onClick={() => inspect({ reason, state: "" })}
          >
            {reason}
            <strong>{String(n)}</strong>
          </button>
        ))}
      </details>
      {details && (
        <IssueList
          key={JSON.stringify(details)}
          {...details}
          version={data}
          onClose={() => inspect(undefined)}
        />
      )}
      {/* Deadlines reflect the server's clock at the last poll. A site
          without a cooldown may still lack a usable posting. */}
      <details>
        <summary>Source health</summary>
        <p className="hint">
          JobForge compares saved listings first, then checks employer sites and
          boards before Adzuna public pages. A cooldown pauses only that site. A
          job can appear under several sites. Times update while this panel is
          open.
        </p>
        <div className="sourceHealth">
          {(data.health || []).map((site: Data) => (
            <div key={site.host}>
              <div>
                <strong>{site.host}</strong>
                {site.host !== "Local cross-provider matching" && (
                  <div>
                    {site.ready ?? 0} ready · {site.cooling ?? 0} on cooldown
                  </div>
                )}
              </div>
              <span className={site.remaining ? "cooling" : ""}>
                {site.remaining
                  ? (site.reason || "Cooldown") +
                    " · " +
                    Math.ceil(site.remaining / 60) +
                    " min left"
                  : site.host === "Local cross-provider matching"
                    ? data.switches.local
                      ? "Automatic comparison on"
                      : "Automatic comparison off"
                    : "No active cooldown"}
              </span>
              <span>
                Last enrichment ·{" "}
                {site.success
                  ? new Date(site.success * 1000).toLocaleString()
                  : "None recorded"}
              </span>
            </div>
          ))}
        </div>
      </details>
      <details>
        <summary>Source performance</summary>
        <p className="hint">
          Since this update. Each job can be checked by several sources or
          checked again. Only the source that supplied an automatically accepted
          description gets credit.
        </p>
        <table className="sourceRates">
          <thead>
            <tr>
              <th>Source</th>
              <th>Checked</th>
              <th>Enriched</th>
              <th>Rate</th>
            </tr>
          </thead>
          <tbody>
            {Object.keys(data.performance).map((name) => {
              const { checked, enriched } = data.performance[name];
              return (
                <tr key={name}>
                  <td>{name}</td>
                  <td>{checked}</td>
                  <td>{enriched}</td>
                  <td>
                    {checked
                      ? ((100 * enriched) / checked).toFixed(1) + "%"
                      : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </details>
      {/* Save each switch independently so a settings draft elsewhere on
           this page cannot replace the durable queue preferences. */}
      <fieldset className="enrichmentSources">
        <legend>Automatic sources</legend>
        {Object.entries({
          local: "Compare saved listings at startup and after private searches",
          boards_enabled: "Check official employer feeds",
          public: "Read permitted public posting pages",
          adzuna_pages: "Include Adzuna public pages",
          discover: "Discover and reuse verified employer feeds",
        }).map(([key, label]) => (
          <label key={key}>
            <input
              type="checkbox"
              checked={!!data.switches[key]}
              disabled={
                busy ||
                (key === "discover" && !data.switches.boards_enabled) ||
                (key === "adzuna_pages" && !data.switches.public)
              }
              onChange={() => control(key)}
            />
            {label}
          </label>
        ))}
        <p className="hint" style={{ gridColumn: "1 / -1" }}>
          Seeing repeated HTTP 403 errors? Uncheck “Include Adzuna public pages”
          to stop those checks. Employer pages, saved comparisons and API
          searches keep their own settings.
        </p>
      </fieldset>
      <details>
        <summary>Verified feeds discovered ({data.feeds.length})</summary>
        {data.feeds.length ? (
          <ul>
            {data.feeds.map((line: string) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p>
            Feeds appear here after a public posting confirms a matching
            opening.
          </p>
        )}
        <p className="hint">
          When discovery and employer feeds are on, future private searches
          include these boards. Paused providers stay off.
        </p>
      </details>
      <div className="toolbar">
        <button
          className="btn primary"
          disabled={
            busy ||
            paused ||
            !jobs.some((j) => j.source === "Adzuna" && !j.fullDescription)
          }
          onClick={() => control("run")}
        >
          Enrich all incomplete jobs
        </button>
        <button
          className="btn"
          disabled={busy}
          onClick={() => control(paused ? "resume" : "pause")}
        >
          {paused ? "Resume" : "Pause"} employer checks
        </button>
        <button
          className="btn"
          disabled={busy || paused || !counts.unavailable}
          onClick={() => control("retry")}
        >
          Retry failed jobs
        </button>
      </div>
      <p className="hint">
        Up to three jobs are checked at once while JobForge is open. Temporary
        errors retry after a cooldown. After three attempts, retry manually once
        the cooldown ends. Restricted or missing pages wait for another source.
        Use Review possible matches to check alternatives. Pausing stops
        background checks. Source preferences save immediately.
      </p>
      <GroupReview run={run} />
      {failed && <p>Counts may be out of date. Retrying…</p>}
      {notice && <p aria-live="polite">{notice}</p>}
    </div>
  );
}

export function JobManagement({ jobs, run }: { jobs: Job[]; run: Run }) {
  const [preview, setPreview] = useState<Data>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  // Keep previews and confirmed operations on the same route so counts correspond to the
  // selected action.
  async function perform(
    action: "missing" | "all" | "enrich" | "preview" | "reset",
  ) {
    setBusy(true);
    setResult("");
    setPreview(undefined);
    const response = await run(
      async () => {
        if (action === "enrich") return request("job-management/enrich", {});
        if (action === "preview") return request("job-management/preview", {});
        if (action === "reset")
          return request("job-management/reset", {
            confirm: "RESET",
            token: preview?.token,
          });
        const hints: Data = {};
        if (!hosted) {
          for (const job of jobs) {
            const fields = suggestions(job, action === "all");
            for (const [key, value] of Object.entries(fields)) {
              const groups = (hints[key] ??= Object.create(null));
              (groups[value] ??= []).push(job.id);
            }
          }
        }
        return request("job-management/review", {
          mode: action,
          suggestions: hints,
        });
      },
      "",
      action !== "preview",
    );
    if (response) {
      if (action === "preview") setPreview(response);
      else setResult(response.message);
    }
    setBusy(false);
  }
  return (
    <section className="card pane wide jobManagement">
      <h2>Job Management</h2>
      <p>
        Recheck {jobs.length.toLocaleString()} jobs from their stored
        descriptions and refresh match ratings. Your corrections stay in place.
        No API credits are used.
      </p>
      <div className="toolbar">
        <button
          className="btn"
          disabled={busy || !jobs.length}
          onClick={() => perform("missing")}
        >
          Re-evaluate missing fields
        </button>
        <button
          className="btn primary"
          disabled={busy || !jobs.length}
          onClick={() => perform("all")}
        >
          Re-evaluate all jobs
        </button>
      </div>
      <p className="hint">
        Missing fields include blanks and N/A. Choose “Re-evaluate all jobs” to
        check previously inferred values too.
      </p>
      {!hosted && (
        <>
          <EmployerChecks run={run} jobs={jobs} />
          <h3>Local comparison only</h3>
          <button
            className="btn"
            disabled={busy || !jobs.some((j) => j.source === "Adzuna")}
            onClick={() => perform("enrich")}
          >
            Enrich Adzuna jobs
          </button>
          <p className="hint">
            Check saved JSearch and employer listings for longer descriptions.
            Automatic comparison is optional. Uncertain matches keep the
            original text.
          </p>
        </>
      )}
      {preview ? (
        <div role="group" aria-label="Confirm job database reset">
          <h3>
            Remove {preview.remove.toLocaleString()} jobs and keep{" "}
            {preview.kept.toLocaleString()}?
          </h3>
          <p>
            This permanently removes untouched feed imports. JobForge keeps
            bookmarks, manually added and edited jobs, notes, applications,
            drafts, resumes and settings.{" "}
            {!hosted &&
              "JSearch and Adzuna will restart from the beginning on the next search. Credentials and credit usage stay unchanged."}
          </p>
          <div className="toolbar">
            <button className="btn" onClick={() => setPreview(undefined)}>
              Cancel
            </button>
            <button className="btn danger" onClick={() => perform("reset")}>
              Confirm reset
            </button>
          </div>
        </div>
      ) : (
        <button
          className="link danger"
          disabled={busy}
          onClick={() => perform("preview")}
        >
          Reset job database
        </button>
      )}
      <div role="status">{busy ? "Checking jobs…" : result}</div>
    </section>
  );
}
