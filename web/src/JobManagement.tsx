// Settings uses this panel to re-evaluate extracted fields or reset job data. Show the scope of
// each operation and refresh after it succeeds.
import { useState } from "react";
import { hosted, request, type Job, type Run, type Data } from "./api";
import { suggestions } from "./jobReview";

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
          <button
            className="btn"
            disabled={busy || !jobs.some((j) => j.source === "Adzuna")}
            onClick={() => perform("enrich")}
          >
            Enrich Adzuna jobs
          </button>
          <p className="hint">
            Check saved JSearch and employer listings for longer descriptions.
            This also runs after private feed refreshes. Uncertain matches keep
            the original text.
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
