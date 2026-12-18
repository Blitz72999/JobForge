// The desktop worker runs independently of this view. Poll small counters
// while the panel is open and let the workspace refresh its job list normally.
import { useEffect, useState } from "react";
import { request, type Job, type Run, type Data } from "./api";

export function Preparation({
  settings,
  jobs,
  run,
  verified,
  preview,
  usOnly,
  hideClearance,
}: {
  settings: Data;
  jobs: Job[];
  run: Run;
  verified: boolean;
  preview: boolean;
  usOnly: boolean;
  hideClearance: boolean;
}) {
  const autonomous = ["Semi-autonomous", "Advanced assisted"].includes(
    settings.autonomy,
  );
  const initial = autonomous && settings.autoPrepare;
  const [enabled, toggle] = useState(initial);
  const [limit, edit] = useState(String(settings.prepareLimit));
  const [mode, choose] = useState(settings.prepareMode);
  const [stats, update] = useState<Data>();
  const [sending, send] = useState(false);
  const [message, notice] = useState("");
  const [offline, mark] = useState(false);
  useEffect(() => {
    let live = true;
    async function poll() {
      try {
        const data = await request("preparation");
        if (live) {
          update(data);
          mark(false);
        }
      } catch {
        if (live) mark(true);
      }
    }
    poll();
    const timer = setInterval(() => {
      if (!document.hidden) poll();
    }, 4000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [sending]);
  const count = Number(limit);
  const changed =
    enabled !== initial ||
    count !== settings.prepareLimit ||
    mode !== settings.prepareMode;
  const filtersChanged =
    enabled &&
    (settings.prepareUS !== usOnly ||
      settings.prepareHideClearance !== hideClearance);
  // Use the full filtered list, including later pages. The server verifies
  // every candidate again when enqueued and immediately before committing.
  const ids = jobs
    .filter(
      (j) =>
        !j.applied &&
        !j.submitted &&
        !j.prepareRequested &&
        stats?.processing !== j.id &&
        ["Discovered", "Shortlisted", "Preparing", "Ready for review"].includes(
          j.status,
        ) &&
        !j.expiry?.label?.startsWith("Expired") &&
        j.report?.recommendation !== "Skip" &&
        (!j.drafts[j.federal ? "Federal resume" : "Resume"] ||
          !j.drafts["Cover letter"]),
    )
    .map((j) => j.id);
  async function queue() {
    if (
      !confirm(
        "Prepare missing documents for " +
          ids.length +
          " eligible jobs across all filtered pages? This one-time run is separate from the automatic daily limit. Existing drafts stay unchanged.",
      )
    )
      return;
    send(true);
    const result = await run(() => request("preparation", { ids }), "");
    if (result) notice(result.count + " jobs queued for preparation.");
    send(false);
  }
  return (
    <section className="prepPanel" aria-label="Document preparation">
      <div className="between">
        <h3>Document preparation</h3>
        <span className="hint">
          {initial ? "Automatic" : "On demand"} · {stats?.automatic ?? 0} of{" "}
          {settings.prepareLimit} automatic jobs today
        </span>
      </div>
      <div className="prepControls">
        <label className="check">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => toggle(e.target.checked)}
          />
          Automatically prepare recommended jobs
        </label>
        <label>
          Daily job limit
          <input
            type="number"
            min={1}
            max={1000}
            value={limit}
            onChange={(e) => edit(e.target.value)}
          />
        </label>
        <label>
          Tailoring mode
          <select value={mode} onChange={(e) => choose(e.target.value)}>
            {["Conservative", "Balanced", "Aggressive"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        <button
          className="btn"
          disabled={
            (!changed && !filtersChanged) ||
            !Number.isInteger(count) ||
            count < 1 ||
            count > 1000 ||
            sending
          }
          onClick={() =>
            run(
              () =>
                request("settings", {
                  ...settings,
                  autoPrepare: enabled,
                  prepareLimit: count,
                  prepareMode: mode,
                  prepareUS: usOnly,
                  prepareHideClearance: hideClearance,
                  autonomy:
                    enabled && !autonomous
                      ? "Semi-autonomous"
                      : settings.autonomy,
                }),
              "Preparation settings saved",
            )
          }
        >
          Save preparation settings
        </button>
      </div>
      {enabled && !autonomous && (
        <p>
          Saving turns on Semi-autonomous mode. Applications still require your
          review and submission.
        </p>
      )}
      <p className="hint">
        Each job gets its missing resume and cover letter. Automatic runs
        include existing matches and use the US and clearance filters saved
        here, regardless of search text. One-time runs include every filtered
        page and bypass the automatic limit.
      </p>
      {filtersChanged && (
        <p>
          Save preparation settings to use your current US and clearance filters
          for automatic runs.
        </p>
      )}
      {preview ? (
        <p>Background generation requires the desktop app.</p>
      ) : !verified ? (
        <p>Verify your master resume to start preparing documents.</p>
      ) : null}
      <div className="prepActions">
        <button
          className="btn primary"
          disabled={sending || !verified || preview || !ids.length || changed}
          onClick={queue}
        >
          Prepare all eligible jobs ({ids.length})
        </button>
        <span aria-live="polite">
          {offline ? (
            "Queue unavailable. Retrying…"
          ) : stats ? (
            <>
              {stats.pending} pending · {stats.processing ? 1 : 0} processing ·{" "}
              {stats.completed} completed today
              {stats.failed > 0 && " · " + stats.failed + " failed today"}
            </>
          ) : (
            "Checking queue…"
          )}
        </span>
      </div>
      {message && <p role="status">{message}</p>}
      {initial && stats?.automatic >= settings.prepareLimit && (
        <p>
          Daily limit reached. Automatic preparation resumes after local
          midnight.
        </p>
      )}
    </section>
  );
}
