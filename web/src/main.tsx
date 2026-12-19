// React starts here. App owns the current page, selected record and shared workspace. Follow
// the context object into each screen to see which actions it can request.
// Both desktop and hosted builds show the same release as the UI package.
import { linkOpenings, collapse } from "./Openings";
import { SourceAnalytics } from "./SourceAnalytics";
import { version } from "../package.json";
import { JobBatch, JobCheck, StatusActions } from "./JobBatch";
import { useNotices } from "./useNotices";
import { needsClearance } from "./clearance";
import { Preparation } from "./Preparation";
import { MatchInsights } from "./MatchInsights";
import { listingVisible } from "./expiration";
import {
  ActionsButton,
  JobActions,
  DocumentHistory,
  remember,
} from "./JobTools";
import { suggestFields } from "./suggestFields";
import { LocationPreference } from "./LocationPreference";
import { usLocation } from "./usLocation";
import { manualFields } from "./jobReview";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import {
  ChartColumn,
  LayoutDashboard,
  Compass,
  Star,
  Landmark,
  FileUser,
  Files,
  Mail,
  Layers,
  Columns3,
  MessagesSquare,
  Puzzle,
  Settings as Gear,
  Settings2,
  Database,
  History,
  Plus,
  Download,
  Upload,
  Bell,
  Power,
  Sun,
  Moon,
  Menu,
  X,
  Search,
  ChevronRight,
  Check,
  LoaderCircle,
  SlidersHorizontal,
  Bookmark,
  Grid2X2,
  List,
  ArrowRight,
  ChevronsUpDown,
} from "lucide-react";
import { SearchPortal } from "./SearchPortal";
import {
  hosted,
  request,
  day,
  rank,
  recommended,
  type State,
  type Job,
  type Run,
} from "./api";
import { Overview, JobList } from "./Overview";
import {
  Profile,
  Settings,
  Answers,
  Studio,
  JobDetails,
  AddJob,
  Modal,
} from "./Editors";
import "./style.css";
const groups = [
  {
    title: "Workspace",
    pages: ["Overview", "Private Jobs", "Federal Jobs", "Recommended Jobs"],
    icons: [LayoutDashboard, Compass, Landmark, Star],
  },
  {
    title: "Applications",
    pages: ["Application Queue", "Application Tracker", "Answer Library"],
    icons: [Layers, Columns3, MessagesSquare],
  },
  {
    title: "Documents",
    pages: [
      "Master Resume",
      "Resume Studio",
      "Cover Letter Studio",
      "Document History",
    ],
    icons: [FileUser, Files, Mail, History],
  },
  {
    title: "System",
    pages: [
      "Settings",
      "Browser Extension",
      "AI Model Settings",
      "Job Source Settings",
      "Activity Logs",
    ],
    icons: [Gear, Puzzle, Settings2, Database, History],
  },
];
if (!hosted) {
  groups[0].pages.push("Source Analytics");
  groups[0].icons.push(ChartColumn);
}
if (hosted) {
  groups[1].pages.pop();
  groups[1].icons.pop();
  groups[3].pages = ["Settings", "Activity Logs"];
  groups[3].icons = [Gear, History];
}
const all = groups.flatMap((g) => g.pages);
const system = groups[3];
const workspaceGroups = groups.slice(0, 3);

const subtitles: Record<string, string> = {
  Overview: hosted
    ? "Your saved jobs and applications. Use Add job to paste a posting. Choose Private Jobs to refresh employer feeds."
    : "Here’s what’s happening with your job search.",
  "Source Analytics":
    "Compare saved openings, applications and the value of paid searches.",
  "Master Resume":
    "Review your information before it’s used in application materials.",
  "Private Jobs":
    "Search private-sector IT roles by specialty, location and experience.",
  "Federal Jobs":
    "Review announcement requirements and map specialized experience.",
  "Application Queue":
    "Prepare shortlisted jobs and review documents before applying.",
  "Recommended Jobs":
    "Incomplete descriptions are excluded. Applied, archived, rejected and withdrawn jobs are excluded.",
  "Application Tracker":
    "Track each application from discovery to a final decision.",
  "Answer Library": "Review and approve reusable screening answers.",
  "Document History":
    "Reopen saved resumes, cover letters and earlier versions.",
  "Resume Studio":
    "Create and compare tailored versions using verified information.",
  "Cover Letter Studio":
    "Draft, edit and approve an introduction for each employer.",
  Settings: "Manage your preferences and local data.",
};
// Keep this form local to recommendations. Saving changes the existing
// match preferences without altering API search areas or spending credits.
function RecommendationArea({
  settings,
  run,
}: {
  settings: State["settings"];
  run: Run;
}) {
  return (
    <details className="matchRule">
      <summary>Edit recommendation area</summary>
      <form
        className="inset"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          run(
            () =>
              request("settings", {
                ...settings,
                base: String(form.get("base")).trim(),
                radius: Number(form.get("radius")),
                extras: String(form.get("extras")).trim(),
                remote: form.has("remote"),
              }),
            "Recommendation area saved",
          );
        }}
      >
        <div className="fields">
          <label>
            Home city and state or ZIP
            <input name="base" defaultValue={settings.base} />
          </label>
          <label>
            Radius in miles
            <input
              name="radius"
              type="number"
              min="0"
              max="3000"
              step="1"
              required
              defaultValue={settings.radius}
            />
          </label>
          <label className="wide">
            Additional cities (comma separated)
            <input name="extras" defaultValue={settings.extras} />
          </label>
        </div>
        <label className="check">
          <input
            name="remote"
            type="checkbox"
            defaultChecked={settings.remote}
          />
          Include remote jobs
        </label>
        <p>
          Distances are approximate. Unknown locations stay in search. This also
          updates your match preferences and leaves feed searches unchanged.
        </p>
        <button className="btn primary">Save area</button>
      </form>
    </details>
  );
}

function MatchThreshold({
  settings,
  run,
}: {
  settings: State["settings"];
  run: Run;
}) {
  const [value, edit] = useState(String(settings.threshold));
  const threshold = Number(value);
  const valid =
    value !== "" &&
    Number.isInteger(threshold) &&
    threshold >= 0 &&
    threshold <= 100;
  return (
    <form
      className="matchThreshold"
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && threshold !== settings.threshold)
          run(
            () => request("settings", { ...settings, threshold }),
            "Match threshold saved",
          );
      }}
    >
      <label>
        Minimum match (%)
        <input
          type="number"
          min={0}
          max={100}
          step={1}
          required
          value={value}
          onChange={(e) => edit(e.target.value)}
        />
      </label>
      <button
        className="btn primary"
        disabled={!valid || threshold === settings.threshold}
      >
        Save threshold
      </button>
    </form>
  );
}
// The retired Adzuna search queried /jobs/us/ only. Older imports
// retained city/county labels but discarded the structured country field.
// This fallback is for display only. Never infer a state or rewrite the job.
function usListing(j: Job) {
  if (usLocation(j.location, j.country)) return true;
  return (
    j.source === "Adzuna" &&
    !j.country?.trim() &&
    !j.manualEntry &&
    !!j.location?.trim() &&
    /^\d+$/.test(j.requisition) &&
    /^https:\/\/www\.adzuna\.com\/(land|details)\//i.test(j.url) &&
    !manualFields(j).some((k) =>
      ["country", "location", "source", "requisition", "url"].includes(k),
    )
  );
}

function App() {
  const [state, set] = useState<State>(),
    [stopping, setStopping] = useState(false),
    [page, pageSet] = useState("Overview"),
    [dialog, setDialog] = useState(""),
    [id, pick] = useState(0),
    [modalId, showJob] = useState(0),
    [documentKind, chooseKind] = useState<string>(),
    [query, Q] = useState(""),
    [mobile, M] = useState(false),
    [availability, showAvailability] = useState("default"),
    [hideClearance, setHideClearance] = useState(
      localStorage.jobforgeHideClearance !== "off",
    ),
    [usOnly, setUSOnly] = useState(localStorage.jobforgeUSOnly !== "off"),
    [light, L] = useState(localStorage.theme === "light"),
    [busy, B] = useState(""),
    [note, N] = useState(""),
    [error, E] = useState(""),
    [ask, A] = useState(""),
    [stage, T] = useState(""),
    [board, K] = useState(false),
    [sort, S] = useState("Best match"),
    [saved, V] = useState(false),
    [limit, I] = useState(25);
  const { notices, due, clearAll, acknowledge } = useNotices(
    state?.jobs,
    dialog === "Job details" ? modalId : undefined,
  );
  // Read one consistent snapshot after each change. Suggested values fill display gaps while
  // saved corrections take precedence.
  // Commit a new cursor only after every page succeeds. Keep the old
  // view available during refresh and discard responses from older runs.
  const library = React.useRef({
    token: "",
    items: new Map<number, Job>(),
    run: 0,
  });
  const refresh = async () => {
    const cache = library.current;
    const generation = ++cache.run;
    const incoming: State = await request(
      "state",
      undefined,
      undefined,
      false,
      cache.token,
    );
    const plan = incoming.catalog;
    if (generation !== cache.run) return;
    if (!plan) {
      set({
        ...incoming,
        jobs: linkOpenings(incoming.jobs.map(suggestFields)),
      });
      return;
    }
    // Settings and activity changes commonly have no changed job rows.
    // Preserve list identity to avoid regrouping and invalidating selectors.
    if (!plan.reset && plan.after === plan.until) {
      set((previous) => ({ ...incoming, jobs: previous?.jobs || [] }));
      return;
    }
    const items = plan.reset ? new Map<number, Job>() : new Map(cache.items);
    let after = plan.after;
    while (after < plan.until) {
      const changes = await request(
        "catalog?after=" + after + "&until=" + plan.until + "&key=" + plan.key,
      );
      if (generation !== cache.run) return;
      for (const id of changes.removed) items.delete(id);
      for (const job of changes.jobs) items.set(job.id, suggestFields(job));
      after = changes.after;
    }
    cache.items = items;
    cache.token = plan.key + "." + after;
    set({
      ...incoming,
      jobs: linkOpenings([...items.values()].sort((a, b) => b.id - a.id)),
    });
  };
  // Wrap screen actions in shared busy, success and error handling. Read-only actions can opt
  // out of reloading the workspace.
  const run: Run = async (fn, msg, reload = true) => {
    B("Working…");
    E("");
    try {
      const result = await fn();
      if (reload) await refresh();
      if (msg) N(msg);
      return result;
    } catch (e: any) {
      E(e.message);
      return undefined;
    } finally {
      B("");
    }
  };
  useEffect(() => {
    run(refresh, "", false);
    const deepLink = () => {
      const match = location.hash.match(/^#job\/(\d+)$/);
      if (match) open(+match[1]);
    };
    deepLink();
    window.addEventListener("hashchange", deepLink);
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setDialog("");
        M(false);
        E("");
      }
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        setDialog("Search");
      }
    };
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("hashchange", deepLink);
    };
  }, []);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(async () => {
      const p = await request("progress").catch(() => null);
      if (p?.active)
        B(
          (p.stage || "Analyzing evidence") +
            (p.waiting ? " · " + p.waiting + " waiting" : ""),
        );
    }, 1300);
    return () => clearInterval(t);
  }, [!!busy]);
  useEffect(() => {
    if (!note) return;
    const t = setTimeout(() => N(""), 3600);
    return () => clearTimeout(t);
  }, [note]);
  // Move between screens while keeping the selected job available for tailoring.
  function go(to: string, job?: number, kind?: string) {
    showAvailability("default");
    pageSet(to === "Interviews" ? "Application Tracker" : to);
    M(false);
    setDialog("");
    Q("");
    V(false);
    T(to === "Interviews" ? "Interviewing" : "");
    I(25);
    E("");
    pick(job || 0);
    chooseKind(kind);
    if (job) remember(job);
    window.scrollTo(0, 0);
  }
  // Dialogs need their own job selection so opening details from a list does not lose the page
  // underneath.
  function open(n: number, actions = false) {
    showJob(n);
    remember(n);
    setDialog(actions ? "Job actions" : "Job details");
  }
  const save = (j: Job) =>
    run(
      () => request("jobs/" + j.id, { saved: !j.saved }),
      j.saved ? "Bookmark removed" : "Job shortlisted",
    );
  useEffect(() => {
    if (
      stopping ||
      !state ||
      dialog ||
      busy ||
      ![
        "Overview",
        "Private Jobs",
        "Federal Jobs",
        "Recommended Jobs",
        "Application Tracker",
        "Application Queue",
      ].includes(page)
    )
      return;
    const latest = state.jobVersion;
    const t = setInterval(async () => {
      if (document.hidden) return;
      try {
        if (
          (hosted
            ? day(new Date())
            : await request("latest-job?version=true")) !== latest
        )
          await refresh();
      } catch {}
    }, 20000);
    return () => clearInterval(t);
  }, [state, page, dialog, busy, stopping]);
  if (stopping)
    return (
      <div className="splash" role="status">
        <img src="/mark.svg" width="42" alt="" />
        <h1>Shutdown requested</h1>
        <p>
          You can close this tab. JobForge will finish active work before it
          exits.
        </p>
        <p>
          Wait for the tray icon to disappear before updating or moving
          JobForge.
        </p>
        <p>To restart, open JobForge from the Windows Start menu.</p>
      </div>
    );
  if (!state && !error) return null;
  if (!state)
    return (
      <div className="splash">
        {error}
        {error && <button onClick={() => location.reload()}>Retry</button>}
      </div>
    );
  const { jobs, profiles, settings } = state;
  const inSettings = system.pages.includes(page);
  const profile = profiles[0];
  const job = jobs.find((j) => j.id === id);
  const modalJob = dialog ? jobs.find((j) => j.id === modalId) : undefined;
  const queue = jobs.filter((j) =>
    ["Shortlisted", "Preparing", "Ready for review"].includes(j.status),
  );
  const tracker = page === "Application Tracker",
    studio = page.endsWith("Studio");
  const context = { state, run, go, open };
  const discoveryPage = [
    "Overview",
    "Recommended Jobs",
    "Federal Jobs",
    "Private Jobs",
  ].includes(page);
  // Apply discovery preferences before the page-specific search. The tracker must still show
  // applications that fall outside the current search.
  const inCountry = discoveryPage && usOnly ? jobs.filter(usListing) : jobs;
  const available = discoveryPage
    ? inCountry.filter((j) =>
        listingVisible(j, availability, settings.hidePossible),
      )
    : jobs;
  const visible =
    discoveryPage && hideClearance
      ? available.filter((j) => !needsClearance(j))
      : available;
  const discovery = { ...context, state: { ...state, jobs: visible } };
  const hidden = jobs.length - inCountry.length;
  const find = (j: Job, q: string) =>
    [j.title, j.company, j.location, j.skills, j.source]
      .join(" ")
      .toLowerCase()
      .includes(q.toLowerCase());
  const quickResults =
    dialog === "Search"
      ? jobs
          .filter(
            (j) =>
              listingVisible(
                j,
                discoveryPage ? availability : "default",
                settings.hidePossible,
              ) &&
              (!hideClearance || !needsClearance(j)) &&
              find(j, ask),
          )
          .slice(0, 10)
      : [];
  // Narrow the list for the current page. The recommendation threshold affects which jobs
  // appear here without rewriting their scores.
  const candidates = (
    page === "Application Queue"
      ? queue
      : tracker || page === "Recommended Jobs"
        ? visible
        : []
  ).filter(
    (j) =>
      find(j, query) &&
      (!stage || j.status === stage) &&
      (!saved || j.saved) &&
      (page !== "Federal Jobs" || j.federal),
  );
  const found = candidates
    .filter(
      (j) => page !== "Recommended Jobs" || recommended(j, settings.threshold),
    )
    .sort(
      sort === "Best match"
        ? rank
        : sort === "Company"
          ? (a, b) => a.company.localeCompare(b.company)
          : (a, b) => b.id - a.id,
    );
  const filtered = page === "Recommended Jobs" ? collapse(found) : found;
  const add = () => setDialog("Add job");
  function Nav() {
    return (
      <aside className={mobile ? "show" : ""}>
        <button className="brand" onClick={() => go("Overview")}>
          <img src="/mark.svg" />
          JobForge
        </button>
        <nav>
          {(inSettings ? [system, ...workspaceGroups] : workspaceGroups).map(
            (group) => (
              <div className="group" key={group.title}>
                <h3>{group.title}</h3>
                {group.pages.map((p, i) => {
                  const Icon = group.icons[i];
                  return (
                    <button
                      key={p}
                      className={page === p ? "active" : ""}
                      onClick={() => go(p)}
                    >
                      <Icon />
                      {p}
                      {p === "Application Queue" && queue.length > 0 && (
                        <em>{queue.length}</em>
                      )}
                    </button>
                  );
                })}
              </div>
            ),
          )}
        </nav>
        <div className="account">
          <button onClick={() => go("Settings")}>
            <span className="avatar">
              {(profile?.name || "Local profile")
                .split(" ")
                .map((s: string) => s[0])
                .slice(0, 2)}
            </span>
            <span>
              <b>{profile?.name || "Local profile"}</b>
              <small>
                {state!.demo ? "Demo workspace" : "Personal workspace"}
              </small>
            </span>
            <ChevronsUpDown size={16} />
          </button>
        </div>
      </aside>
    );
  }
  const screen = (
    <div className={"app " + (light ? "light" : "")}>
      {Nav()}
      {mobile && (
        <div className="overlay navOverlay" onClick={() => M(false)} />
      )}
      <div className="body">
        <header>
          <button
            className="icon menu"
            aria-label="Menu"
            onClick={() => M(true)}
          >
            <Menu />
          </button>
          <button
            className="globalSearch"
            onClick={() => {
              A("");
              setDialog("Search");
            }}
          >
            <Search size={18} />
            <span>Search jobs, companies, and more...</span>
            <kbd>Ctrl K</kbd>
          </button>
          <div className="rightHead">
            {hosted && (
              <a
                href="/JobForge-Windows.zip"
                download
                aria-label="Download for Windows"
                className="btn secondary win"
              >
                <Download /> <span>Windows app</span>
              </a>
            )}
            <button className="local" onClick={() => go("Settings")}>
              <i />
              {hosted
                ? state.demo
                  ? "Sample data"
                  : "Browser storage"
                : state.preview
                  ? "Sample data"
                  : "Local mode"}
            </button>
            <span className="buildVersion" title="JobForge version">
              v{version}
            </span>
            <span className="separator" />
            <button
              className="icon"
              aria-label="Toggle theme"
              onClick={() => {
                localStorage.theme = light ? "dark" : "light";
                L(!light);
              }}
            >
              {light ? <Moon /> : <Sun />}
            </button>
            <button
              className="icon bell"
              aria-label="Notifications"
              onClick={() => setDialog("Notifications")}
            >
              <Bell />
              {!!notices.length && <i />}
            </button>
            <button
              className={"icon settingsGear" + (inSettings ? " selected" : "")}
              aria-label="Settings"
              title={`Settings · JobForge v${version}`}
              onClick={() => go("Settings")}
            >
              <Gear />
            </button>
            {!hosted && state.desktop && (
              <button
                className="icon stopJobForge"
                title="Stop JobForge"
                aria-label="Stop JobForge"
                disabled={!!busy}
                onClick={() => setDialog("Stop JobForge?")}
              >
                <Power />
              </button>
            )}
          </div>
        </header>
        <main>
          <div className="heading">
            <div>
              <h1>{page}</h1>
              {subtitles[page] && (
                <p>
                  {subtitles[page]}{" "}
                  {hosted &&
                    ["Overview", "Federal Jobs", "Private Jobs"].includes(
                      page,
                    ) &&
                    state.jobs.some((j) => j.sample) &&
                    "Includes fictional sample jobs."}
                </p>
              )}
            </div>
            {[
              "Overview",
              "Private Jobs",
              "Recommended Jobs",
              "Application Tracker",
              "Federal Jobs",
              "Application Queue",
            ].includes(page) && (
              <div className="actions">
                {page === "Overview" && (
                  <button
                    className="btn secondary"
                    onClick={() => go("Master Resume")}
                  >
                    <Upload />
                    Upload resume
                  </button>
                )}
                <button className="btn primary" onClick={add}>
                  <Plus />
                  Add job
                </button>
              </div>
            )}
          </div>
          {discoveryPage && (
            <div className="toolbar countryFilter">
              <LocationPreference
                key={String(settings.locationAsked) + settings.homeState}
                settings={settings}
                run={run}
              />
              <label className="check">
                <input
                  type="checkbox"
                  checked={usOnly}
                  onChange={(e) => {
                    const on = e.target.checked;
                    setUSOnly(on);
                    localStorage.jobforgeUSOnly = on ? "on" : "off";
                    I(25);
                  }}
                />{" "}
                US only
              </label>
              <label
                className="check"
                title="Keeps postings that allow you to obtain clearance after applying. Check the full announcement for details."
              >
                <input
                  type="checkbox"
                  checked={hideClearance}
                  onChange={(e) => {
                    setHideClearance(e.target.checked);
                    localStorage.jobforgeHideClearance = e.target.checked
                      ? "on"
                      : "off";
                    I(25);
                  }}
                />
                Hide jobs requiring active clearance
              </label>
              <label className="listingAvailability">
                Availability
                <select
                  value={availability}
                  onChange={(e) => {
                    showAvailability(e.target.value);
                    I(25);
                  }}
                >
                  <option value="default">
                    {settings.hidePossible
                      ? "Active (default)"
                      : "Active & possibly expired"}
                  </option>
                  {!settings.hidePossible && (
                    <option value="active">Active only</option>
                  )}
                  <option value="possible">Possibly expired</option>
                  <option value="expired">Expired</option>
                  <option value="all">All listings</option>
                </select>
              </label>
              <span>
                {usOnly
                  ? `${hidden} hidden across searches, including remote jobs without a US location.`
                  : "Showing all countries and unspecified locations."}{" "}
                {hideClearance && (
                  <>
                    {available.length - visible.length} hidden for active
                    clearance. Jobs that allow you to obtain clearance remain
                    visible.{" "}
                  </>
                )}
                Application Tracker keeps every job.
              </span>
            </div>
          )}
          {["Overview", "Recommended Jobs"].includes(page) && !profile && (
            <section className="card setup between">
              <div>
                <h2>Set up your master resume</h2>
                <p>Import a DOCX, PDF or TXT file to start matching jobs.</p>
              </div>
              <button
                className="btn primary"
                onClick={() => go("Master Resume")}
              >
                Get started <ArrowRight />
              </button>
            </section>
          )}
          {page === "Federal Jobs" || page === "Private Jobs" ? (
            <SearchPortal
              key={page}
              fed={page === "Federal Jobs"}
              {...discovery}
              save={save}
            />
          ) : page === "Overview" ? (
            <Overview
              {...discovery}
              state={{ ...state, jobs: collapse(visible) }}
              allJobs={jobs}
              save={save}
            />
          ) : page === "Source Analytics" ? (
            <SourceAnalytics state={state} run={run} open={open} />
          ) : page === "Master Resume" ? (
            <Profile {...context} job={job} />
          ) : page === "Answer Library" ? (
            <Answers {...context} job={job} />
          ) : page === "Document History" ? (
            <DocumentHistory jobs={jobs} go={go} run={run} />
          ) : studio ? (
            <Studio
              key={page + id + documentKind}
              {...context}
              job={job}
              initialKind={documentKind}
              change={(n) => {
                pick(n);
                chooseKind(undefined);
              }}
              letter={page.startsWith("Cover")}
            />
          ) : inSettings ? (
            <Settings key={page} {...context} page={page} />
          ) : (
            <>
              <div className="toolbar">
                <label className="filter">
                  <Search size={17} />
                  <input
                    value={query}
                    placeholder="Search jobs"
                    onChange={(e) => Q(e.target.value)}
                  />
                </label>
                <select
                  aria-label="Stage"
                  value={stage}
                  onChange={(e) => T(e.target.value)}
                >
                  <option value="">All statuses</option>
                  {state.statuses.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
                <select
                  aria-label="Sort"
                  value={sort}
                  onChange={(e) => S(e.target.value)}
                >
                  {["Best match", "Newest", "Company"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                <button
                  className={"btn " + (saved ? "primary" : "")}
                  onClick={() => V(!saved)}
                >
                  <Bookmark />
                  Saved
                </button>
                {tracker && (
                  <button className="btn" onClick={() => K(!board)}>
                    {board ? (
                      <>
                        <List />
                        Table
                      </>
                    ) : (
                      <>
                        <Grid2X2 />
                        Kanban
                      </>
                    )}
                  </button>
                )}
              </div>
              {page === "Recommended Jobs" && profile && (
                <MatchInsights
                  jobs={candidates}
                  settings={settings}
                  open={open}
                />
              )}
              {tracker && board ? (
                <JobBatch jobs={filtered}>
                  <div className="board">
                    {state.statuses.map((s) => (
                      <section
                        className="card"
                        key={s}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={(e) => {
                          const n = +e.dataTransfer.getData("text/plain");
                          if (
                            s === "Applied" &&
                            !confirm("Record an already submitted application?")
                          )
                            return;
                          run(() => request("jobs/" + n, { status: s }));
                        }}
                      >
                        <h2>{s}</h2>
                        {filtered
                          .filter((j) => j.status === s)
                          .map((j) => (
                            <div className="boardItem" key={j.id}>
                              <JobCheck job={j} />
                              <button
                                draggable
                                onDragStart={(e) =>
                                  e.dataTransfer.setData(
                                    "text/plain",
                                    String(j.id),
                                  )
                                }
                                onClick={() => open(j.id)}
                              >
                                <b>{j.title}</b>
                                <small>{j.company}</small>
                              </button>
                              <ActionsButton job={j} open={open} />
                            </div>
                          ))}
                      </section>
                    ))}
                  </div>
                </JobBatch>
              ) : (
                <section className="card recommendations">
                  <div className="between">
                    <h2>{filtered.length} jobs</h2>
                    {page === "Recommended Jobs" ? (
                      <MatchThreshold
                        key={settings.threshold}
                        settings={settings}
                        run={run}
                      />
                    ) : (
                      <button
                        className="link"
                        onClick={() =>
                          go(hosted ? "Settings" : "Job Source Settings")
                        }
                      >
                        <SlidersHorizontal size={16} />
                        Preferences
                      </button>
                    )}
                  </div>
                  {page === "Recommended Jobs" && (
                    <p className="matchRule">
                      <strong>{settings.threshold}% minimum match</strong> ·
                      {settings.base
                        ? `Within ${settings.radius} miles of ${settings.base}`
                        : settings.homeState
                          ? `In ${settings.homeState}`
                          : "No home city set"}
                      {settings.extras && " and additional cities"}
                      {settings.remote && ", plus remote jobs"}. Jobs with
                      missing core specialties are excluded. These rules also
                      apply to Top matches
                      {!hosted && " and document preparation"}.
                      {profile &&
                        !filtered.length &&
                        (query || stage || saved
                          ? " Clear the search, stage or Saved filter to see more jobs."
                          : " Check your US only filter or lower the minimum above.")}
                    </p>
                  )}
                  {page === "Recommended Jobs" && (
                    <RecommendationArea
                      key={JSON.stringify([
                        settings.base,
                        settings.radius,
                        settings.extras,
                        settings.remote,
                      ])}
                      settings={settings}
                      run={run}
                    />
                  )}
                  {page === "Recommended Jobs" && !hosted && !state.demo && (
                    <Preparation
                      key={[
                        settings.autonomy,
                        settings.autoPrepare,
                        settings.prepareMode,
                        settings.prepareLimit,
                        settings.prepareUS,
                        settings.prepareHideClearance,
                      ].join("-")}
                      settings={settings}
                      jobs={filtered}
                      run={run}
                      verified={!!profile?.verified}
                      preview={state.preview}
                      usOnly={usOnly}
                      hideClearance={hideClearance}
                    />
                  )}
                  <JobList
                    key={page}
                    results={filtered}
                    jobs={filtered.slice(0, limit)}
                    open={open}
                    save={save}
                    tracker={tracker || page === "Application Queue"}
                  />
                  {filtered.length > limit && (
                    <button className="btn more" onClick={() => I(limit + 25)}>
                      Show more
                    </button>
                  )}
                </section>
              )}
            </>
          )}
        </main>
      </div>
      {dialog && (
        <Modal title={dialog} close={() => setDialog("")}>
          {dialog === "Stop JobForge?" && !hosted && state.desktop ? (
            <>
              <p>
                Save any edits in all JobForge tabs first. Active work will
                finish, then scheduled searches will pause until JobForge starts
                again. Ollama will stay running.
              </p>
              <p>
                To keep searches running in the background, cancel and close
                just this tab.
              </p>
              <div className="toolbar">
                <button autoFocus className="btn" onClick={() => setDialog("")}>
                  Cancel
                </button>
                <button
                  className="btn danger"
                  disabled={!!busy}
                  onClick={async () => {
                    const result = await run(
                      () => request("desktop/stop", {}),
                      "",
                      false,
                    );
                    if (result?.stopping) setStopping(true);
                  }}
                >
                  <Power />
                  Stop JobForge
                </button>
              </div>
            </>
          ) : dialog === "Add job" ? (
            <AddJob
              {...context}
              sector={
                page === "Federal Jobs"
                  ? "Federal"
                  : page === "Private Jobs"
                    ? "Private"
                    : ""
              }
            />
          ) : dialog === "Job actions" && modalJob ? (
            <JobActions {...context} job={modalJob} save={save} busy={!!busy} />
          ) : dialog === "Job details" && modalJob ? (
            <JobDetails
              key={modalId}
              {...context}
              job={modalJob}
              onDeleted={() => {
                // Drop the extension deep link so reload cannot reopen a deleted listing.
                if (location.hash === "#job/" + modalId)
                  history.replaceState(
                    null,
                    "",
                    location.pathname + location.search,
                  );
                setDialog("");
              }}
            />
          ) : dialog === "Search" ? (
            <>
              <input
                autoFocus
                placeholder="Find a job, employer or page"
                value={ask}
                onChange={(e) => A(e.target.value)}
              />
              {all
                .filter((x) => x.toLowerCase().includes(ask.toLowerCase()))
                .slice(0, 4)
                .map((x) => (
                  <button key={x} className="result" onClick={() => go(x)}>
                    {x}
                    <ChevronRight />
                  </button>
                ))}
              <JobBatch jobs={quickResults}>
                {quickResults.map((j) => (
                  <div className="batchPicker" key={j.id}>
                    <JobCheck job={j} />
                    <button className="result" onClick={() => open(j.id)}>
                      {j.title} · {j.company}
                      <ChevronRight />
                    </button>
                  </div>
                ))}
              </JobBatch>
            </>
          ) : (
            <>
              {!!notices.length && (
                <div className="between">
                  <b>{notices.length} unread</b>
                  <button className="link" onClick={clearAll}>
                    Clear all
                  </button>
                </div>
              )}
              <JobBatch jobs={notices}>
                {notices.map((j) => (
                  <div className="batchPicker" key={j.id}>
                    <JobCheck job={j} />
                    <button
                      className="result"
                      onClick={() => {
                        acknowledge(j);
                        open(j.id);
                      }}
                    >
                      <span>
                        <b>{j.title}</b>
                        <small>
                          {j.company} ·{" "}
                          {due.has(j.id) ? "Follow-up " + j.followup : j.status}
                        </small>
                      </span>
                      <ChevronRight />
                    </button>
                  </div>
                ))}
              </JobBatch>
              {!notices.length && <p>No unread notifications.</p>}
            </>
          )}
        </Modal>
      )}
      {busy && (
        <div className="busy">
          <LoaderCircle />
          {busy}
        </div>
      )}
      {(note || error) && (
        <button
          role="alert"
          className={"toast " + (error ? "error" : "")}
          onClick={() => {
            E("");
            N("");
          }}
        >
          {error ? <X /> : <Check />}
          {error || note}
        </button>
      )}
    </div>
  );
  return (
    <StatusActions.Provider value={{ run, statuses: state.statuses }}>
      {screen}
    </StatusActions.Provider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
