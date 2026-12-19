// Job lists share the same controls and update route. Each list owns its
// selection so an action in a dialog cannot change rows behind it.
import { issueOf } from "./descriptionQuality";
import { createContext, useContext, useState, type ReactNode } from "react";
import { request, type Run, type Job } from "./api";

export const StatusActions = createContext<{
  run: Run;
  statuses: string[];
} | null>(null);
const Selection = createContext<{
  keys: Set<string>;
  toggle: (job: Job) => void;
} | null>(null);

// A status change or a reused database ID invalidates the old selection.
const key = (job: Job) =>
  JSON.stringify([job.id, job.stamp, job.status, job.history.length]);
export function JobCheck({ job }: { job: Job }) {
  const context = useContext(Selection);
  if (!context) return null;
  return (
    <input
      className="jobCheck"
      type="checkbox"
      aria-label={`Select job ${job.title} at ${job.company}, ${job.location}`}
      checked={context.keys.has(key(job))}
      onChange={() => context.toggle(job)}
    />
  );
}

export function JobBatch({
  jobs,
  shown = jobs,
  children,
}: {
  jobs: Job[];
  shown?: Job[];
  children: ReactNode;
}) {
  const actions = useContext(StatusActions);
  const [keys, setKeys] = useState(new Set<string>());
  const [target, setTarget] = useState("");
  const [confirming, confirm] = useState(false);
  // Keep selections across pages, but exclude anything outside the filter.
  // A changed result set cancels the confirmation and drops hidden selections.
  const selected = jobs.filter((j) => keys.has(key(j)));
  if (selected.length !== keys.size) {
    setKeys(new Set(selected.map(key)));
    confirm(false);
  }
  if (!actions || !jobs.length) return children;
  const { run, statuses } = actions;
  const partial = jobs.filter((j) => !!issueOf(j));
  const changes = selected.filter((j) => j.status !== target);
  const allShown = shown.length > 0 && shown.every((j) => keys.has(key(j)));
  function replace(list: Job[]) {
    setKeys(new Set(list.map(key)));
    confirm(false);
  }
  function toggle(list: Job[], add: boolean) {
    const next = new Set(keys);
    for (const j of list)
      if (add) next.add(key(j));
      else next.delete(key(j));
    setKeys(next);
    confirm(false);
  }
  async function update() {
    const jobs = changes.map((j) => ({
      id: j.id,
      stamp: j.stamp,
      status: j.status,
      transitions: j.history.length,
    }));
    const result = await run(
      () => request("job-status", { jobs, status: target }),
      `${jobs.length} ${jobs.length === 1 ? "job" : "jobs"} moved to ${target}`,
    );
    if (result) {
      replace([]);
      setTarget("");
    }
  }
  return (
    <Selection.Provider
      value={{ keys, toggle: (j) => toggle([j], !keys.has(key(j))) }}
    >
      <div className="jobBatch">
        <div className="batchTools">
          <label>
            <input
              className="jobCheck"
              type="checkbox"
              checked={allShown}
              onChange={() => toggle(shown, !allShown)}
            />{" "}
            Select shown
          </label>
          {jobs.length > shown.length && (
            <button className="link" onClick={() => replace(jobs)}>
              Select all results ({jobs.length})
            </button>
          )}
          {!!partial.length && (
            <button
              className="link"
              title="Replace selection with incomplete results across all pages"
              onClick={() => replace(partial)}
            >
              Select partial ({partial.length})
            </button>
          )}
          {!!selected.length && (
            <>
              <strong>{selected.length} selected</strong>
              <button className="link" onClick={() => replace([])}>
                Clear selection
              </button>
              <select
                aria-label="New job status"
                value={target}
                onChange={(e) => {
                  setTarget(e.target.value);
                  confirm(false);
                }}
              >
                <option value="">Change status…</option>
                {statuses.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
              <button
                className="btn primary"
                disabled={!target || !changes.length || confirming}
                onClick={() => confirm(true)}
              >
                Update status
              </button>
            </>
          )}
        </div>
        {confirming && (
          <div
            className="inset batchConfirm"
            role="group"
            aria-label="Confirm job status"
          >
            <b>
              Move {changes.length} {changes.length === 1 ? "job" : "jobs"} to{" "}
              {target}?
            </b>
            <p>
              {target === "Applied"
                ? "Confirm you already submitted these applications. JobForge will record today's date and save a snapshot. Nothing will be sent."
                : target === "Discovered"
                  ? "These jobs will leave the queue and lose their bookmarks. Drafts and application history stay saved."
                  : target === "Archived"
                    ? "These jobs will leave the queue. Bookmarks, drafts and history stay saved."
                    : "Existing drafts and application history stay saved."}
            </p>
            <details>
              <summary>Review affected jobs</summary>
              <ul>
                {changes.map((j) => (
                  <li key={j.id}>
                    {j.title} · {j.company} · {j.location} · {j.status}
                  </li>
                ))}
              </ul>
            </details>
            <div className="batchTools">
              <button className="btn" onClick={() => confirm(false)}>
                Cancel
              </button>
              <button className="btn primary" onClick={update}>
                Confirm update ({changes.length})
              </button>
            </div>
          </div>
        )}
      </div>
      {children}
    </Selection.Provider>
  );
}
