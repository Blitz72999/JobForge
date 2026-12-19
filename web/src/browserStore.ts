// The standalone site emulates workspace routes locally. IndexedDB holds the current browser's
// changes separately from the Windows SQLite database.
import {
  defaults,
  availability,
  observe,
  clean,
  cleanupPlan,
  validDays,
} from "./expiration";
import { manualFields, resetPreview, reviewLocal } from "./jobReview";
import { type Job, type Data, type State, day } from "./api";
import { compose, normalize, report, matrix } from "./localMatch";
import { readResume, download, exportDraft } from "./browserFiles";
import { pullBoards } from "./publicFeeds";
import { eligible, locationIndex, type Atlas } from "./discovery";
const db = new Promise<IDBDatabase>((resolve, reject) => {
  const request = indexedDB.open("JobForgePrivate", 1);
  request.onupgradeneeded = () => request.result.createObjectStore("records");
  request.onsuccess = () => resolve(request.result);
  request.onerror = () =>
    reject(Error("Enable site storage for this browser workspace."));
});
// Wait for IndexedDB before handing data back to the caller. Reads and writes use the same
// workspace key.
async function record(key: string, value?: unknown, clear = false) {
  const store = await db;
  return new Promise<any>((resolve, reject) => {
    const tx = store.transaction(
      "records",
      value === undefined ? "readonly" : "readwrite",
    );
    const table = tx.objectStore("records");
    if (clear) table.clear();
    const req = value === undefined ? table.get(key) : table.put(value, key);
    tx.oncomplete = () => resolve(req.result);
    tx.onabort = () =>
      reject(Error("Could not save. Check available browser storage."));
  });
}
let current: State;
let places: Atlas = new Map();
let lastCleanup = "";
const stamp = () => new Date().toISOString();
async function initial(): Promise<State> {
  const response = await fetch("/workspace.json");
  if (!response.ok) throw Error("Could not load the initial workspace.");
  return response.json();
}
// Use the bundled workspace only to initialize a browser. Reopening the site should preserve
// the user's edits.
async function loadWorkspace(): Promise<State> {
  const data: State = (await record("state")) || current || (await initial());
  if (data.demo || data.jobs.some((j) => j.sample === true)) {
    data.jobs = data.jobs.filter((j) => j.sample !== true);
    if (data.demo)
      data.profiles = data.profiles.filter(
        (p) => p.email !== "alex@example.com" || p.name !== "Alex Morgan",
      );
    data.demo = false;
    data.preview = false;
    data.activity = data.activity.filter(
      (a) => a.message !== "Sample workspace created",
    );
    await record("state", data);
  }
  data.settings = { ...defaults, ...data.settings };
  return data;
}
// Interpret the same paths the desktop sends to FastAPI. Keep returned objects compatible with
// the shared screens.
export async function localRequest(
  path: string,
  body: any,
  method?: string,
): Promise<any> {
  if (path === "progress") return { active: false };
  // Rebuild computed fields for display from the current profile and job records. This is where
  // a new profile affects browser scores.
  if (path === "state") {
    current = await loadWorkspace();
    places = await locationIndex().catch(() => new Map());
    const today = day(new Date());
    if (current.settings.autoCleanup && today !== lastCleanup) {
      const result = clean(current);
      if (result.removed) {
        current.activity.unshift({
          message: result.message,
          stamp: stamp(),
          id: String(Date.now()),
        });
        await record("state", current);
      }
      lastCleanup = today;
    }
    // Refresh legacy reports in memory until the next workspace save.
    if (current.jobs.some((j) => j.report && j.report.proseVersion !== 5)) {
      for (const j of current.jobs)
        j.report = report(j, current.profiles[0], current.settings, places);
    }
    const { revisions, ...view } = current;
    const output = structuredClone(view);
    output.jobVersion = today;
    output.jobs.forEach(
      (j) => (j.expiry = availability(j, output.settings, today)),
    );
    return output;
  }
  if (path === "documents" && method !== "DELETE")
    return (current.revisions ?? []).map(({ text, ...info }) => info);
  if (path.startsWith("documents/")) {
    const revision = current.revisions?.find(
      (r) => r.id === Number(path.split("/")[1]),
    );
    if (!revision) throw Error("This version is unavailable.");
    return { text: revision.text };
  }
  const feeds = path.startsWith("search?")
    ? await pullBoards(current.jobs)
    : null;
  const state = structuredClone(
      feeds ||
        path === "job-status" ||
        path === "documents" ||
        path.startsWith("job-management/") ||
        /^jobs\/\d+\/delete/.test(path)
        ? await loadWorkspace()
        : current,
    ),
    profile = state.profiles[0],
    id = Date.now();
  const url = new URL("/" + path, location.origin),
    [, kind, n, op] = url.pathname.split("/");
  const job = state.jobs.find((j) => j.id === +n);
  const recalc = (j: Job) => {
    j.report =
      state.demo && !j.sample
        ? null
        : report(j, state.profiles[0], state.settings, places);
    delete j.analysis;
  };
  function status(j: Job, next: string) {
    if (next === j.status) return;
    if (next === "Applied") {
      if (j.applied) throw Error("Already recorded as applied.");
      j.applied = day(new Date());
      j.submitted = structuredClone({
        drafts: j.drafts,
        answers: j.answers,
        report: j.report,
      });
    }
    if (next === "Shortlisted") j.saved = true;
    if (next === "Discovered") j.saved = false;
    j.history.push({ stamp: stamp(), status: next });
    j.status = next;
  }
  async function write(
    value?: any,
    messages = ["Saved " + kind + " " + (op || "")],
  ) {
    const time = stamp();
    state.activity.unshift(
      ...messages.map((message, i) => ({
        message,
        stamp: time,
        id: id + "-" + i,
      })),
    );
    await record("state", state);
    current = state;
    return value;
  }
  // Validate against a fresh clone and persist once. A stale selection or an
  // invalid Applied transition leaves every original record untouched.
  if (path === "job-status") {
    if (!state.statuses.includes(body.status) || !body.jobs?.length)
      throw Error("Choose jobs and a valid status.");
    const byId = new Map(state.jobs.map((j) => [j.id, j]));
    let changed = 0;
    for (const item of body.jobs) {
      const row = byId.get(item.id);
      if (
        !row ||
        row.stamp !== item.stamp ||
        row.status !== item.status ||
        row.history.length !== item.transitions
      )
        throw Error(
          "The selected jobs changed. Refresh and select them again.",
        );
      byId.delete(item.id);
      if (row.status !== body.status) {
        status(row, body.status);
        changed++;
      }
    }
    return write(
      { changed },
      changed
        ? [`Bulk status update · ${changed} moved to ${body.status}`]
        : [],
    );
  }
  // Remove the selected draft through the document history route so the next read reflects the
  // deletion.
  if (kind === "documents" && method === "DELETE") {
    // Change only the fresh workspace clone until every version has passed
    // the same identity checks. One IndexedDB write commits the entire batch.
    const items: Data[] = Array.isArray(body) ? body : [body];
    if (!items.length) throw Error("Select at least one document.");
    for (const item of items) {
      const owner = state.jobs.find((j) => j.id === item.job);
      const conflict = new Error(
        "This document changed. Reopen Document History and try again.",
      );
      if (
        !owner ||
        !["Resume", "Federal resume", "Cover letter"].includes(item.kind) ||
        !item.updated
      )
        throw conflict;
      const active = owner.drafts[item.kind]?.updated === item.updated;
      if (item.revision == null) {
        if (!active) throw conflict;
        delete owner.drafts[item.kind];
      } else {
        const versions = state.revisions ?? [];
        const index = versions.findIndex(
          (d) =>
            d.id === item.revision &&
            d.job === item.job &&
            d.kind === item.kind &&
            d.updated === item.updated,
        );
        if (active || index < 0) throw conflict;
        versions.splice(index, 1);
      }
    }
    if (Array.isArray(body))
      return write({ deleted: true }, [
        `Document History · ${items.length} documents removed`,
      ]);
    return write({ deleted: true }, [
      body.kind + (body.revision ? " version removed" : " draft removed"),
    ]);
  }
  // Check the cleanup plan before removing records. The preview lets users see how many jobs
  // are protected.
  if (kind === "job-management" && n === "cleanup") {
    if (!body) {
      const { remove, protected: kept, token } = cleanupPlan(state);
      return { remove, protected: kept, token };
    }
    if (body.confirm !== "CLEAN" || typeof body.token !== "string")
      throw Error("Preview cleanup first.");
    const result = clean(state, body.token);
    return write(result, [result.message]);
  }
  if (kind === "job-management") {
    if (n === "review" && ["all", "missing"].includes(body.mode)) {
      const all = body.mode === "all";
      let changed = 0,
        skipped = 0;
      for (const j of state.jobs) {
        try {
          if (reviewLocal(j, all)) changed++;
        } catch {
          skipped++;
          continue;
        }
        recalc(j);
      }
      const message = `Re-evaluated ${all ? "all fields" : "missing fields"} · ${state.jobs.length} jobs checked · ${changed} updated · ${skipped} skipped`;
      return write({ message }, [message]);
    }
    const { remove, kept, token, ids } = resetPreview(state);
    if (n === "preview") return { remove, kept, token };
    if (n !== "reset" || body?.confirm !== "RESET" || body.token !== token)
      throw Error("Your job list changed. Preview the reset again.");
    state.jobs = state.jobs.filter((j) => !ids.has(j.id));
    const message = `Reset job database · ${remove} jobs removed · ${kept} kept`;
    return write({ message }, [message]);
  }
  // Keep the original upload available separately from the editable profile extracted from its
  // text.
  if (kind === "import") {
    const file = body.get("file"),
      parsed = await readResume(file);
    await record("file" + id, file);
    state.files.unshift({ name: file.name, id, stamp: stamp() });
    return write({ ...parsed, original: id });
  }
  // Read the existing browser file without adding a file or profile version.
  if (kind === "reparse") {
    const file = await record("file" + n);
    if (!file)
      throw Error("The saved original is unavailable. Upload the file again.");
    return { ...(await readResume(file)), original: +n };
  }
  if (kind === "original") {
    const file = await record("file" + n);
    return download(file, file.name);
  }
  if (kind === "profile") {
    if (!body.name?.trim() || !body.verified)
      throw Error("Verify your profile first.");
    if (state.demo) {
      state.profiles = [];
      state.demo = false;
      for (const j of state.jobs)
        if (j.sample) {
          j.drafts = {};
          delete j.submitted;
        }
    }
    state.profiles.unshift({ ...body, id, stamp: stamp() });
    state.jobs.forEach(recalc);
    return write();
  }
  if (
    kind === "data" &&
    method === "DELETE" &&
    url.searchParams.get("confirm") === "DELETE"
  ) {
    const empty = { ...state, settings: (await initial()).settings };
    Object.assign(empty, {
      demo: false,
      jobs: [],
      revisions: [],
      profiles: [],
      files: [],
      activity: [],
      answers: [],
    });
    await record("state", empty, true);
    current = empty;
    sessionStorage.removeItem("jobforge-search-private");
    sessionStorage.removeItem("jobforge-search-federal");
    return;
  }
  if (kind === "settings") {
    if (
      !validDays(body.possibleDays) ||
      !validDays(body.retentionDays) ||
      body.threshold < 0 ||
      body.threshold > 100 ||
      body.minimum < 0 ||
      Object.values<number>(body.weights).some((w) => w < 0 || w > 100)
    )
      throw Error("Check pay and percentage ranges.");
    state.settings = body;
    state.jobs.forEach(recalc);
    return write();
  }
  if (kind === "backup")
    return download(
      new Blob([JSON.stringify(state, null, 2)]),
      "JobForge-browser-records.json",
    );
  if (kind === "shortlist") {
    let count = 0;
    for (const j of state.jobs)
      if (
        body.ids.includes(j.id) &&
        eligible(j) &&
        !availability(j, state.settings).label.startsWith("Expired")
      ) {
        status(j, "Shortlisted");
        j.saved = true;
        count++;
      }
    return write(count);
  }
  function insert(row: Data, jobId: number) {
    if (
      state.jobs.some(
        (j) =>
          !j.sample &&
          ((j.url && j.url === row.url) ||
            (!(
              j.requisition &&
              row.requisition &&
              j.requisition !== row.requisition
            ) &&
              [j.title, j.company, j.location].join("|").toLowerCase() ===
                [row.title, row.company, row.location]
                  .join("|")
                  .toLowerCase())),
      )
    )
      return false;
    const newJob = {
      ...row,
      manualEntry: !feeds,
      sourceFields:
        row.sourceFields ?? Object.keys(body).filter((k) => !!body[k]),
      id: jobId,
      stamp: stamp(),
      drafts: {},
      history: [],
      answers: [],
      status: "Discovered",
      notes: "",
      applied: "",
      followup: "",
      saved: false,
    } as unknown as Job;
    recalc(newJob);
    state.jobs.unshift(newJob);
    return true;
  }
  // Public boards can be read from the browser when the provider permits it. Desktop API keys
  // stay on the Windows side.
  if (feeds) {
    let count = 0;
    let next = Math.max(id, ...state.jobs.map((j) => j.id + 1));
    const added = new Map<string, number>();
    for (const row of feeds.postings)
      if (insert(row, next++)) {
        count++;
        added.set(row.company, (added.get(row.company) || 0) + 1);
      }
    observe(state.jobs, feeds.inventories);
    const cleanup = state.settings.autoCleanup ? clean(state) : undefined;
    const reports = Array.from(feeds.counts, ([company, total]) => {
      const n = added.get(company) || 0;
      return `${company} · ${total} IT jobs found · ${n} new · ${total - n} already imported`;
    });
    return write({ count, errors: feeds.errors, reports }, [
      ...feeds.errors,
      ...(cleanup?.removed ? [cleanup.message] : []),
      `Manual search · ${count} new jobs, ${feeds.errors.length} feed errors`,
      ...reports,
    ]);
  }
  if (kind === "jobs" && !n) {
    if (!insert(normalize({ source: "Manual", ...body }), id))
      throw Error("This job is already saved.");
    return write(id);
  }
  // Once a job ID resolves, handle edits and document actions against that specific posting.
  // Mirror desktop confirmation against the latest browser workspace, including
  // history stored outside the job. Never remove other members of a duplicate group.
  if (kind === "jobs" && (op === "delete-preview" || op === "delete")) {
    if (!job) throw Error("Listing unavailable.");
    const revisions = (state.revisions ?? []).filter((r) => r.job === job.id);
    const answers = state.answers.filter((a) => a.job === job.id);
    const token = JSON.stringify([job, revisions, answers]);
    if (op === "delete-preview")
      return {
        token,
        title: job.title,
        company: job.company,
        status: job.status,
        drafts: Object.keys(job.drafts).length,
        revisions: revisions.length,
        answers: answers.length,
        notes: !!job.notes,
      };
    if (body?.confirm !== "DELETE" || body.token !== token)
      throw Error("Listing changed. Review deletion again.");
    state.jobs = state.jobs.filter((j) => j.id !== job.id);
    state.revisions = (state.revisions ?? []).filter((r) => r.job !== job.id);
    state.answers = state.answers.filter((a) => a.job !== job.id);
    return write({ deleted: job.id }, ["Job listing deleted"]);
  }
  if (job) {
    if (!op) {
      if (body.status) status(job, body.status);
      if (body.saved != null) {
        job.saved = body.saved;
        if (["Shortlisted", "Discovered"].includes(job.status))
          status(job, job.saved ? "Shortlisted" : "Discovered");
      }
      for (const k of ["notes", "followup", "applied"])
        if (body[k]) job[k] = body[k];
      if ("notes" in body) job.notes = body.notes;
      if ("followup" in body) job.followup = body.followup;
      return write();
    }
    if (op === "correct") {
      const changes = normalize(body);
      const edits = manualFields(job);
      job.original ??= structuredClone(job);
      job.manualFields = Array.from(
        new Set([
          ...edits,
          ...Object.keys(changes).filter((k) => changes[k] !== (job[k] ?? "")),
        ]),
      );
      Object.assign(job, changes);
      recalc(job);
      return write();
    }
    if (op === "matrix")
      return matrix(job, state.demo && !job.sample ? undefined : profile);
    if (op === "export")
      return exportDraft(
        job.drafts[url.searchParams.get("kind")!],
        url.searchParams.get("fmt")!,
        job.id,
      );
    if (!profile || (state.demo && !job.sample))
      throw Error(
        "Upload and verify your master resume to tailor this posting.",
      );
    function archive(kind: string) {
      const previous = job!.drafts[kind];
      if (!previous) return;
      const versions = (state.revisions ??= []);
      versions.push({
        id: Math.max(Date.now(), (versions.at(-1)?.id ?? 0) + 1),
        job: job!.id,
        kind,
        updated: previous.updated,
        generatedAt: previous.generatedAt,
        approved: previous.approved,
        text: previous.text,
      });
    }
    if (op === "revision") {
      if (!body.text?.trim()) throw Error("Draft cannot be empty.");
      archive(body.kind);
      job.drafts[body.kind] = {
        generatedAt: job.drafts[body.kind]?.updated,
        ...job.drafts[body.kind],
        ...body,
        updated: stamp(),
      };
      return write();
    }
    const opts = {
      mode: url.searchParams.get("mode") || "Balanced",
      tone: job.federal ? "Formal federal" : "Professional",
      pages: 2,
      template: "Master",
      kind: job.federal ? "Federal resume" : "Resume",
    };
    if (op === "analyze") {
      const d = await compose(job, profile, opts);
      job.analysis = { method: d.method, evidence: d.evidence };
      return write();
    }
    if (op === "generate" || op === "prepare") {
      const list =
        op === "prepare"
          ? [opts, { ...opts, kind: "Cover letter", template: "Modern" }]
          : [body];
      for (const v of list)
        if (
          op === "generate" ||
          url.searchParams.get("replace") === "true" ||
          !job.drafts[v.kind]
        ) {
          const draft = await compose(job, profile, v);
          archive(v.kind);
          job.drafts[v.kind] = { ...draft, generatedAt: draft.updated };
        }
      if (["Discovered", "Shortlisted", "Preparing"].includes(job.status))
        status(job, op === "prepare" ? "Ready for review" : "Preparing");
      return write();
    }
  }
  throw Error("This feature requires the local Windows installation.");
}
