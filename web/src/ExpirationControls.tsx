// Show a posting's availability and manage retention settings. Cleanup has a preview step so
// users can review the scope first.
import { useState } from "react";
import { hosted, request, type Data, type Job, type Run } from "./api";
import { validDays } from "./expiration";

export function Availability({
  job,
  details = false,
}: {
  job: Job;
  details?: boolean;
}) {
  const info = job.expiry;
  if (!info || (!details && info.label === "Active")) return null;
  const badge = (
    <span
      className={
        "availability " +
        (info.label === "Active"
          ? "active"
          : info.label === "Possibly expired"
            ? "uncertain"
            : "closed")
      }
      title={info.reason}
    >
      {info.label}
    </span>
  );
  return details ? (
    <div className="availabilityDetail">
      {badge}
      <span>{info.reason}</span>
    </div>
  ) : (
    badge
  );
}

export function ExpirationControls({
  settings,
  run,
  saved,
}: {
  settings: Data;
  run: Run;
  saved: (patch: Data) => void;
}) {
  const [possible, setPossible] = useState(String(settings.possibleDays));
  const [retention, setRetention] = useState(String(settings.retentionDays));
  const [auto, setAuto] = useState<boolean>(settings.autoCleanup);
  const [hide, setHide] = useState<boolean>(settings.hidePossible);
  const [preview, setPreview] = useState<Data>();
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  const patch = {
    possibleDays: Number(possible),
    retentionDays: Number(retention),
    autoCleanup: auto,
    hidePossible: hide,
  };
  const valid = validDays(patch.possibleDays) && validDays(patch.retentionDays);
  const changed = Object.entries(patch).some(([k, v]) => settings[k] !== v);
  const save = async () => {
    if (!valid || !changed) return;
    setBusy(true);
    const ok = await run(async () => {
      await request("settings", { ...settings, ...patch });
      return true;
    }, "Expiration settings saved");
    if (ok) saved(patch);
    setBusy(false);
  };
  // Ask storage for the eligible records before confirming removal. Storage applies the
  // protection rules again.
  async function clean(confirm: boolean) {
    setBusy(true);
    setResult("");
    const response = await run(
      () =>
        request(
          "job-management/cleanup",
          confirm ? { confirm: "CLEAN", token: preview?.token } : null,
          "POST",
        ),
      "",
      confirm,
    );
    setPreview(confirm ? undefined : response);
    if (confirm && response) setResult(response.message);
    setBusy(false);
  }
  return (
    <section className="card pane wide expirationSettings">
      <h2>Job expiration</h2>
      <p>
        Confirmed closures are hidden after the closing date. Employer listings
        expire after two complete refreshes without the posting. A failed
        refresh never counts.
      </p>
      <div
        className="fields"
        onChange={() => {
          setPreview(undefined);
          setResult("");
        }}
      >
        <label>
          Flag as possibly expired after (days)
          <input
            type="number"
            min={1}
            max={3650}
            value={possible}
            onChange={(e) => setPossible(e.target.value)}
          />
        </label>
        <label>
          Additional days before removal
          <input
            type="number"
            min={1}
            max={3650}
            value={retention}
            onChange={(e) => setRetention(e.target.value)}
          />
        </label>
      </div>
      {valid ? (
        <p className="hint">
          Without a confirmed closing date, jobs are flagged on day{" "}
          {patch.possibleDays + 1} and eligible for removal on day{" "}
          {patch.possibleDays + patch.retentionDays + 1}. A recent employer
          board confirmation restarts the age count. Confirmed closures have a{" "}
          {patch.retentionDays}-day retention period.
        </p>
      ) : (
        <p role="alert">Use whole numbers from 1 to 3,650 days.</p>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={hide}
          onChange={(e) => {
            setHide(e.target.checked);
            setPreview(undefined);
          }}
        />
        Hide possibly expired jobs by default
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={auto}
          onChange={(e) => {
            setAuto(e.target.checked);
            setPreview(undefined);
          }}
        />
        Automatically remove expired jobs after retention
      </label>
      <p className="hint">
        Cleanup runs{" "}
        {hosted
          ? "when you open this workspace and after feed refreshes"
          : "at startup, daily while JobForge runs and after feed refreshes"}
        . It only removes untouched imports. Bookmarks, manual entries, edits,
        notes, applications and documents are protected.
      </p>
      <div className="toolbar">
        <button
          className="btn primary"
          disabled={busy || !valid || !changed}
          onClick={save}
        >
          Save expiration settings
        </button>
        <button
          className="btn"
          disabled={busy || changed}
          onClick={() => clean(false)}
        >
          Preview cleanup
        </button>
      </div>
      {preview && !changed && (
        <div className="inset" role="group" aria-label="Expired job cleanup">
          <b>
            {preview.remove} eligible for removal · {preview.protected}{" "}
            protected
          </b>
          <p>
            Only jobs past the retention period are counted. Removal is
            permanent. Search progress and API credits stay unchanged.
          </p>
          <div className="toolbar">
            <button
              className="btn"
              disabled={busy}
              onClick={() => setPreview(undefined)}
            >
              Cancel
            </button>
            <button
              className="btn danger"
              disabled={busy || !preview.remove}
              onClick={() => clean(true)}
            >
              Remove expired jobs
            </button>
          </div>
        </div>
      )}
      {result && <p role="status">{result}</p>}
    </section>
  );
}
