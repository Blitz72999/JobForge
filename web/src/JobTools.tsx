// Reusable job actions and selectors connect lists, tailoring and document history through a
// stable job ID.
import { useEffect, useMemo, useState } from "react";
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  FileText,
  Mail,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  day,
  hosted,
  request,
  type Data,
  type Job,
  type Run,
  type State,
} from "./api";

type Go = (page: string, id?: number, kind?: string) => void;
const pageSize = 10;
// A tab-local list for the Recent filter. Viewing a job never selects it in a studio.
let viewed: number[] = [];
// Keep recent selections handy without changing which jobs were actually saved by the
// applicant.
export function remember(id: number) {
  viewed = [id, ...viewed.filter((n) => n !== id)].slice(0, 50);
}
export function ActionsButton({
  job,
  open,
}: {
  job: Job;
  open: (id: number, actions?: boolean) => void;
}) {
  return (
    <button
      className="icon jobActions"
      aria-label={"Job actions for " + job.title + " at " + job.company}
      title="Tailor documents or generate a package"
      onClick={() => open(job.id, true)}
    >
      <Sparkles size={17} />
    </button>
  );
}

export function JobActions({
  job: j,
  state,
  go,
  open,
  save,
  run,
  busy,
}: {
  job: Job;
  state: State;
  go: Go;
  open: (id: number) => void;
  save: (j: Job) => void;
  run: Run;
  busy: boolean;
}) {
  const resume = j.federal ? "Federal resume" : "Resume";
  const ready = j.drafts[resume] && j.drafts["Cover letter"];
  const canGenerate =
    state.profiles[0]?.verified && !(hosted && state.demo && !j.sample);
  // Request the combined package for this posting. The server handles both documents under one
  // job ID.
  async function prepare() {
    if (ready) return open(j.id);
    if (!canGenerate) return go("Master Resume", j.id);
    const ok = await run(async () => {
      await request("jobs/" + j.id + "/prepare", {});
      return true;
    }, "Application package ready for review");
    if (ok) open(j.id);
  }
  return (
    <div className="packageActions">
      <h2>{j.title}</h2>
      <p>
        {[j.company, j.location, j.requisition].filter(Boolean).join(" · ")}
      </p>
      <button className="btn" onClick={() => go("Resume Studio", j.id)}>
        <FileText />
        Tailor resume
      </button>
      <button className="btn" onClick={() => go("Cover Letter Studio", j.id)}>
        <Mail />
        Cover letter
      </button>
      <button className="btn primary" disabled={busy} onClick={prepare}>
        <Sparkles />
        {ready
          ? "Review package"
          : canGenerate
            ? "Generate package"
            : "Verify master resume to generate"}
      </button>
      {!ready && canGenerate && (
        <small>
          Generate missing documents in Balanced mode and keep existing drafts.
        </small>
      )}
      <div className="between">
        <button className="link" onClick={() => open(j.id)}>
          View posting
        </button>
        <button className="link" disabled={busy} onClick={() => save(j)}>
          <Bookmark size={15} /> {j.saved ? "Remove bookmark" : "Save job"}
        </button>
      </div>
    </div>
  );
}

function Pages({
  start,
  total,
  move,
}: {
  start: number;
  total: number;
  move: (n: number) => void;
}) {
  if (!total) return null;
  return (
    <div className="pagesBar">
      <span>
        {start + 1}–{Math.min(total, start + pageSize)} of{" "}
        {total.toLocaleString()}
      </span>
      <button
        type="button"
        className="btn"
        disabled={!start}
        onClick={() => move(start - pageSize)}
      >
        <ChevronLeft /> Previous
      </button>
      <button
        type="button"
        className="btn"
        disabled={start + pageSize >= total}
        onClick={() => move(start + pageSize)}
      >
        Next <ChevronRight />
      </button>
    </div>
  );
}
const terms = (q: string) => q.toLowerCase().trim().split(/\s+/);
function matches(j: Job, words: string[]) {
  if (!words[0]) return true;
  const text = [
    j.title,
    j.company,
    j.location,
    j.requisition,
    j.series,
    j.grade,
  ]
    .join(" ")
    .toLowerCase();
  return words.every((word) => text.includes(word));
}
function SearchField({
  value,
  onChange,
}: {
  value: string;
  onChange: (s: string) => void;
}) {
  return (
    <label className="filter">
      <Search size={17} />
      <input
        type="search"
        aria-label="Search by job, employer, location or announcement"
        placeholder="Job, employer, location or announcement"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
const saved = (j: Job) => j.saved || j.status === "Shortlisted";
const drafted = (j: Job) => Object.keys(j.drafts).length > 0;
// Search within the current selection category. Pass the chosen ID back to the screen so its
// drafts follow the selection.
export function JobSelect({
  jobs,
  value,
  set,
  blank = false,
}: {
  jobs: Job[];
  value?: number;
  set: (id: number) => void;
  blank?: boolean;
}) {
  const current = jobs.find((j) => j.id === value);
  const [show, toggle] = useState(false);
  const [q, query] = useState(""),
    [sector, filter] = useState("All sectors"),
    [tab, choose] = useState("Suggested"),
    [start, move] = useState(0);
  const expanded = show || (!current && !blank);
  const results = useMemo(() => {
    if (!expanded) return [];
    const words = terms(q);
    const order = new Map(viewed.map((id, i) => [id, i]));
    const buckets: Job[][] = [[], [], [], []];
    for (const j of jobs) {
      if (
        (sector !== "All sectors" && !!j.federal !== (sector === "Federal")) ||
        !matches(j, words)
      )
        continue;
      const recent = order.has(j.id);
      if (
        (tab === "Saved jobs" && !saved(j)) ||
        (tab === "Recently viewed" && !recent) ||
        (tab === "In progress" && !drafted(j) && j.status !== "Preparing")
      )
        continue;
      const bucket =
        tab === "Suggested"
          ? saved(j)
            ? 0
            : drafted(j)
              ? 1
              : recent
                ? 2
                : 3
          : tab === "Recently viewed"
            ? 2
            : 3;
      buckets[bucket].push(j);
    }
    buckets[2].sort((a, b) => order.get(a.id)! - order.get(b.id)!);
    return buckets.flat();
  }, [jobs, expanded, tab, q, sector]);
  function select(id: number) {
    if (id) remember(id);
    set(id);
    toggle(false);
  }
  const offset = start < results.length ? start : 0;
  return (
    <div className="jobChooser">
      {(current || blank) && (
        <div className="selectedPosting">
          <div>
            <b>{current?.title || "General answer"}</b>
            {current && (
              <small>
                {[current.company, current.location, current.requisition]
                  .filter(Boolean)
                  .join(" · ")}
              </small>
            )}
          </div>
          <button
            type="button"
            className="btn"
            aria-expanded={expanded}
            onClick={() => toggle(!show)}
          >
            {expanded ? "Cancel" : current ? "Change job" : "Select a job"}
          </button>
        </div>
      )}
      {expanded && (
        <div className="pickerPanel">
          <div className="pickerSearch">
            <SearchField
              value={q}
              onChange={(s) => {
                query(s);
                move(0);
              }}
            />
            <select
              aria-label="Job sector"
              value={sector}
              onChange={(e) => {
                filter(e.target.value);
                move(0);
              }}
            >
              {["All sectors", "Private", "Federal"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </div>
          <div className="pickerTabs">
            {[
              "Suggested",
              "Saved jobs",
              "In progress",
              "Recently viewed",
              "All jobs",
            ].map((name) => (
              <button
                key={name}
                aria-pressed={tab === name}
                onClick={() => {
                  choose(name);
                  move(0);
                }}
              >
                {name}
              </button>
            ))}
          </div>
          {tab === "Suggested" && (
            <p className="hint">
              Saved and shortlisted jobs appear first, followed by drafts,
              recent views and other jobs.
            </p>
          )}
          {blank && (
            <button className="link" onClick={() => select(0)}>
              Use a general answer
            </button>
          )}
          {results.slice(offset, offset + pageSize).map((j) => (
            <button
              key={j.id}
              className="pickerRow"
              onClick={() => select(j.id)}
            >
              <span>
                <b>{j.title}</b>
                <small>
                  {[j.company, j.location, j.requisition]
                    .filter(Boolean)
                    .join(" · ")}
                </small>
                <small>
                  {[
                    j.federal ? "Federal" : "Private",
                    j.grade,
                    saved(j) && "Saved",
                    drafted(j) && "Has drafts",
                    viewed.includes(j.id) && "Recent",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </small>
              </span>
              {j.report?.score != null && (
                <span className="score">{j.report.score}% match</span>
              )}
              <span className="mint">Select</span>
            </button>
          ))}
          {!results.length && (
            <p className="empty">
              {jobs.length
                ? "No matches. Try All jobs or change your search."
                : "Add a job or refresh your feeds to get started."}
            </p>
          )}
          <Pages start={offset} total={results.length} move={move} />
        </div>
      )}
    </div>
  );
}

type Version = {
  job: Job;
  kind: string;
  updated: string;
  generatedAt?: string;
  approved: boolean;
  id?: number;
};
// Browse stored versions in pages and remove unwanted drafts by their own ID.
export function DocumentHistory({
  jobs,
  go,
  run,
}: {
  jobs: Job[];
  go: Go;
  run: Run;
}) {
  const [removing, selectRemoval] = useState<Version>();
  const [pending, setPending] = useState(false);
  const [archive, load] = useState<Data[]>([]),
    [error, fail] = useState("");
  const [q, query] = useState(""),
    [date, filter] = useState(""),
    [kind, type] = useState("All documents"),
    [start, move] = useState(0);
  const [preview, view] = useState<Version>(),
    [text, show] = useState("");
  useEffect(() => {
    let active = true;
    request("documents")
      .then((rows) => {
        if (active) load(rows);
      })
      .catch(() => {
        if (active) fail("Earlier versions could not be loaded.");
      });
    return () => {
      active = false;
    };
  }, [jobs]);
  useEffect(() => {
    if (!preview) return;
    let active = true;
    show("");
    request("documents/" + preview.id)
      .then((r) => {
        if (active) show(r.text);
      })
      .catch(() => {
        if (active) show("Version unavailable.");
      });
    return () => {
      active = false;
    };
  }, [preview]);
  const versions = useMemo(() => {
    const byId = new Map(jobs.map((j) => [j.id, j]));
    const list: Version[] = [];
    for (const job of jobs)
      for (const [kind, d] of Object.entries(job.drafts)) {
        list.push({
          job,
          kind,
          updated: d.updated,
          generatedAt: d.generatedAt,
          approved: d.approved,
        });
      }
    for (const d of archive) {
      const job = byId.get(d.job);
      if (job && job.drafts[d.kind]?.updated !== d.updated)
        list.push({
          job,
          id: d.id,
          kind: d.kind,
          updated: d.updated,
          generatedAt: d.generatedAt,
          approved: d.approved,
        });
    }
    return list.sort((a, b) => Date.parse(b.updated) - Date.parse(a.updated));
  }, [jobs, archive]);
  function changePage(offset: number) {
    selectRemoval(undefined);
    view(undefined);
    move(offset);
  }
  const words = terms(q);
  const results = versions.filter(
    (d) =>
      matches(d.job, words) &&
      (kind === "All documents" || d.kind === kind) &&
      (!date || day(new Date(d.generatedAt || d.updated)) === date),
  );
  async function remove(d: Version) {
    setPending(true);
    const result = await run(
      () =>
        request(
          "documents",
          {
            job: d.job.id,
            kind: d.kind,
            updated: d.updated,
            revision: d.id,
          },
          "DELETE",
        ),
      d.id ? "Version removed" : "Draft removed",
    );
    if (result?.deleted) {
      load((rows) =>
        rows.filter((row) =>
          d.id
            ? row.id !== d.id
            : !(
                row.job === d.job.id &&
                row.kind === d.kind &&
                row.updated === d.updated
              ),
        ),
      );
      if (preview?.id === d.id) view(undefined);
      selectRemoval(undefined);
      if (start && start >= results.length - 1) move(start - pageSize);
    }
    setPending(false);
  }
  return (
    <section className="card pane documentLog">
      <div className="pickerSearch">
        <SearchField
          value={q}
          onChange={(s) => {
            query(s);
            changePage(0);
          }}
        />
        <select
          aria-label="Document type"
          value={kind}
          onChange={(e) => {
            type(e.target.value);
            changePage(0);
          }}
        >
          {["All documents", "Resume", "Federal resume", "Cover letter"].map(
            (k) => (
              <option key={k}>{k}</option>
            ),
          )}
        </select>
        <label>
          Generated on
          <input
            type="date"
            value={date}
            onChange={(e) => {
              filter(e.target.value);
              changePage(0);
            }}
          />
        </label>
      </div>
      <p className="hint">
        Open the latest draft in its studio or read an earlier version. Older
        records without a generation date use the saved date.
      </p>
      {error && <p role="alert">{error}</p>}
      {preview && (
        <div className="inset">
          <div className="between">
            <b>
              {preview.kind} · {preview.job.title} · {preview.job.company}
            </b>
            <button className="link" onClick={() => view(undefined)}>
              Close preview
            </button>
          </div>
          <p>Saved {new Date(preview.updated).toLocaleString()} · Read only</p>
          <pre>{text || "Loading…"}</pre>
        </div>
      )}
      {results.slice(start, start + pageSize).map((d) => (
        <div className="documentItem" key={d.id || d.job.id + "-" + d.kind}>
          <div className="documentEntry">
            <button
              className="pickerRow"
              onClick={() => {
                if (d.id) {
                  show("");
                  view(d);
                  window.scrollTo(0, 0);
                } else
                  go(
                    d.kind === "Cover letter"
                      ? "Cover Letter Studio"
                      : "Resume Studio",
                    d.job.id,
                    d.kind,
                  );
              }}
            >
              <span>
                <b>
                  {d.kind} · {d.job.title}
                </b>
                <small>
                  {[d.job.company, d.job.location, d.job.requisition]
                    .filter(Boolean)
                    .join(" · ")}
                </small>
                <small>
                  {d.approved ? "Approved" : "Draft"} ·{" "}
                  {d.generatedAt
                    ? "Generated " + new Date(d.generatedAt).toLocaleString()
                    : "Saved " + new Date(d.updated).toLocaleString()}
                  {d.generatedAt && d.updated !== d.generatedAt
                    ? " · Updated " + new Date(d.updated).toLocaleString()
                    : ""}
                </small>
              </span>
              <span className="mint">
                {d.id ? "View version" : "Open draft"}
              </span>
            </button>
            <button
              type="button"
              className="icon removeDocument"
              aria-label={`Remove ${d.id ? "version" : "draft"} of ${d.kind} for ${d.job.title} at ${d.job.company}`}
              title={d.id ? "Remove version" : "Remove draft"}
              disabled={pending}
              aria-expanded={removing === d}
              onClick={() => selectRemoval(removing === d ? undefined : d)}
            >
              <Trash2 size={17} />
            </button>
          </div>
          {removing === d && (
            <div
              className="inset removeConfirm"
              role="group"
              aria-label="Confirm removal"
            >
              <b>
                Remove this {d.approved ? "approved " : ""}
                {d.kind.toLowerCase()} {d.id ? "version" : "draft"}?
              </b>
              <p>
                {d.id
                  ? "Only this saved version will be deleted."
                  : "This deletes the current draft from the studio and job package."}{" "}
                Other versions and submitted copies stay saved. This cannot be
                undone.
              </p>
              <div className="toolbar">
                <button
                  className="btn"
                  disabled={pending}
                  onClick={() => selectRemoval(undefined)}
                >
                  Cancel
                </button>
                <button
                  className="btn danger"
                  disabled={pending}
                  onClick={() => remove(d)}
                >
                  {d.id ? "Remove version" : "Remove draft"}
                </button>
              </div>
            </div>
          )}
        </div>
      ))}
      {!results.length && (
        <p className="empty">
          {versions.length
            ? "No documents match these filters."
            : "Generated resumes and cover letters will appear here."}
        </p>
      )}
      <Pages start={start} total={results.length} move={changePage} />
    </section>
  );
}
