// Federal and private searches share a screen. A source request collects listings while
// discovery.searchJobs filters the ones already in memory.
import { issueOf } from "./descriptionQuality";
import { Signals, Pay, collapse } from "./Openings";
import { JobBatch, JobCheck } from "./JobBatch";
import { Availability } from "./ExpirationControls";
import { FederalApplication } from "./FederalApplication";
import { AdzunaStatus } from "./AdzunaStatus";
import { ActionsButton } from "./JobTools";
import { SearchCredits } from "./SearchCredits";
import { inState, stateOptions } from "./usLocation";
import { scoreWarning } from "./PrivateMatches";
import { PostingAge } from "./PostingAge";
import { useEffect, useState, useMemo } from "react";
import {
  Bookmark,
  SlidersHorizontal,
  RotateCcw,
  Search,
  Sparkles,
  Landmark,
  BriefcaseBusiness,
  Check,
  Download,
} from "lucide-react";
import { type Job, type State, type Run, request, rank, hosted } from "./api";
import {
  defaults,
  grades,
  occupations,
  travelCode,
  travelOptions,
  specialties,
  levels,
  ranges,
  experience,
  eligible,
  searchJobs,
  locationIndex,
  locate,
  type Filters,
  type Atlas,
} from "./discovery";

const salaries = [
  50000, 60000, 75000, 90000, 100000, 125000, 150000, 175000, 200000, 250000,
];

export function SearchPortal({
  state,
  fed,
  run,
  go,
  save,
  open,
}: {
  state: State;
  fed: boolean;
  run: Run;
  go: (s: string) => void;
  save: (j: Job) => void;
  open: (id: number) => void;
}) {
  const key = "jobforge-search-" + (fed ? "federal" : "private");
  const [f, set] = useState<Filters>(() => ({
    ...defaults,
    ...JSON.parse(sessionStorage.getItem(key) || "{}"),
  }));
  const [loading, loadingSet] = useState(false);
  const [map, A] = useState<Atlas>(new Map()),
    [limit, N] = useState(30),
    [notice, B] = useState(""),
    [shortlist, H] = useState(false),
    [size, K] = useState(10),
    [minimum, T] = useState(state.settings.threshold);
  useEffect(() => {
    locationIndex()
      .then(A)
      .catch(() => B("Could not load the US location index. Reload to retry."));
  }, []);
  function update(changes: Partial<Filters>) {
    const next = { ...f, ...changes };
    if (!next.distance && next.sort === "Distance") next.sort = "Newest";
    set(next);
    sessionStorage.setItem(key, JSON.stringify(next));
    N(30);
    B("");
    H(false);
  }
  function choice(
    k: keyof Filters,
    label: string,
    values: string[],
    placeholder = "Any",
    labels?: string[],
  ) {
    return (
      <label>
        {label}
        <select value={f[k]} onChange={(e) => update({ [k]: e.target.value })}>
          {placeholder && <option value="">{placeholder}</option>}
          {values.map((v, i) => (
            <option key={v} value={v}>
              {labels?.[i] || v}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const [nationwide, wide] = useState(false);
  const [next, showNext] = useState<Record<string, string>>({});
  const [group, groupSet] = useState(true);
  const { results: allResults, counts } = useMemo(() => {
    const counts: Record<string, number> = {};
    const results = searchJobs(state.jobs, fed, f, map, counts);
    if (
      state.settings.homeState &&
      !nationwide &&
      !f.location &&
      f.sort === "Newest"
    ) {
      const local = (j: Job) =>
        Number(inState(j.location || "", state.settings.homeState));
      results.sort((a, b) => local(b) - local(a));
    }
    return { results, counts };
  }, [state.jobs, fed, f, map, state.settings.homeState, nationwide]);
  const results = group ? collapse(allResults) : allResults;
  const proposals = results
    .filter((j) => eligible(j) && j.report!.score >= minimum)
    .sort(rank)
    .slice(0, size);
  const enabled =
    hosted || fed
      ? []
      : ["JSearch", "Adzuna"].filter((key) => state.settings[key]);
  const hasBoards =
    enabled.length > 0 ||
    state.settings.boards
      .split("\n")
      .some((x: string) => x.trim() && !x.startsWith("USAJOBS "));
  useEffect(() => {
    if (!enabled.length) return;
    let stale = false;
    const timer = setTimeout(() => {
      request(
        "search/next?" +
          new URLSearchParams({
            keyword: f.q,
            location: f.location,
            nationwide: String(nationwide),
          }),
      )
        .then((x) => {
          if (!stale) showNext(x);
        })
        .catch(() => {
          if (!stale) showNext({});
        });
    }, 250);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [state, f.q, f.location, nationwide, fed]);
  const source = async (restart = false) => {
    loadingSet(true);
    B("Checking job feeds…");
    const result = await run(async () => {
      const query = new URLSearchParams({
        sector: fed ? "Federal" : "Private",
        keyword: f.q,
        nationwide: String(nationwide && !fed),
        restart: String(restart),
        location: f.location,
        series: /^(all|\d{4})$/.test(f.series) ? f.series : "",
      });
      return request("search?" + query, {});
    });
    B(
      result
        ? result.count +
            " new IT postings imported. Counts are before display filters.\n" +
            [...result.errors, ...(result.reports || [])].join("\n")
        : "Could not refresh sources.",
    );
    loadingSet(false);
  };
  const dateError = f.min && f.max && +f.min > +f.max;
  return (
    <>
      <section className="card discovery">
        <div className="toolbar">
          <label className="filter">
            <Search size={17} />
            <input
              type="search"
              placeholder={
                fed
                  ? "Search titles, agencies or announcement numbers"
                  : "Search titles, employers or skills"
              }
              aria-label="Search jobs"
              value={f.q}
              onChange={(e) => update({ q: e.target.value })}
            />
          </label>
          <button
            className={"btn " + (f.saved ? "primary" : "")}
            onClick={() => update({ saved: f.saved ? "" : "yes" })}
          >
            <Bookmark />
            {fed ? "Shortlisted" : "Saved"}
          </button>
          <button
            className="btn"
            onClick={() => {
              wide(false);
              update(defaults);
            }}
          >
            <RotateCcw />
            Reset
          </button>
          {(!hosted || !fed) && (
            <button
              className="btn"
              disabled={
                loading ||
                (fed && !!f.series && !/^(all|\d{4})$/.test(f.series))
              }
              onClick={
                hosted || fed || hasBoards
                  ? () => source()
                  : () => go("Job Source Settings")
              }
            >
              <Download />
              {fed
                ? "Search USAJOBS"
                : hosted || hasBoards
                  ? "Refresh feeds"
                  : "Set up sources"}
            </button>
          )}
          {fed && (
            <button className="btn primary" onClick={() => H(!shortlist)}>
              <Sparkles />
              Generate shortlist
            </button>
          )}
        </div>
        {hosted && (
          <p className="findSource">
            {fed
              ? "Filter jobs saved in this browser or "
              : "Refresh feeds imports IT roles from Okta, Zscaler, SentinelOne, Palantir, Vanta and Arista Networks. For other employers, "}{" "}
            <a
              target="_blank"
              rel="noreferrer"
              className="mint"
              href={
                fed
                  ? "https://www.usajobs.gov/Search/Results?" +
                    new URLSearchParams({
                      j:
                        f.series === "all"
                          ? Object.keys(occupations).join(";")
                          : f.series || "2210",
                      k: f.q,
                      l: f.location,
                    })
                  : "https://www.indeed.com/jobs?" +
                    new URLSearchParams({
                      q: f.q || f.specialty || "Information Technology",
                      l: f.location,
                      radius: f.distance || "25",
                    })
              }
            >
              search {fed ? "USAJOBS" : "Indeed"} ↗
            </a>{" "}
            and paste a posting into Add job.{" "}
            {fed && "Use Windows for USAJOBS API imports."}
          </p>
        )}
        {!hosted && (
          <p className="findSource">
            {fed && !f.series
              ? "Search uses your configured USAJOBS feeds or defaults to 2210. "
              : "Imports run independently of your resume. "}
            <button className="link" onClick={() => go("Job Source Settings")}>
              Manage sources and schedule
            </button>
          </p>
        )}
        {enabled.length > 0 && (
          <div className="apiScope">
            {enabled.map((name) => (
              <SearchCredits
                key={name}
                name={name}
                settings={state.settings}
                busy={loading}
              />
            ))}
            <div className="toolbar">
              <label>
                Search area
                <select
                  disabled={loading}
                  value={nationwide ? "us" : "auto"}
                  onChange={(e) => {
                    const us = e.target.value === "us";
                    wide(us);
                    if (us) update({ location: "", distance: "" });
                    showNext({});
                  }}
                >
                  <option value="auto">
                    {f.location ||
                      (state.settings.homeState
                        ? stateOptions[state.settings.homeState] +
                          " first, then US"
                        : state.settings.apiLocation || "Default location")}
                  </option>
                  <option value="us">United States now</option>
                </select>
              </label>
              <button
                className="link"
                disabled={loading}
                onClick={() => {
                  if (
                    confirm(
                      "Start this search from the beginning for the enabled APIs? This uses your normal API credits.",
                    )
                  )
                    source(true);
                }}
              >
                Restart search
              </button>
            </div>
            {Object.entries(next).map(([provider, hint]) => (
              <div key={provider}>
                <b>{provider}</b> · {hint}
              </div>
            ))}
            <p className="hint">
              Refresh feeds also queries {enabled.join(" and ")} for “
              {f.q.trim() || state.settings.apiQuery}”. Refresh continues each
              saved search.{" "}
              {enabled.includes("JSearch") && state.settings.JSearchExpanded
                ? "Expanded JSearch can use the full remaining daily budget in one refresh. " +
                  (f.q.trim()
                    ? "Only your typed keyword will be used. "
                    : "Saved IT topics are included. ")
                : enabled.includes("JSearch") &&
                    state.settings.JSearchRecentFirst
                  ? "JSearch checks today’s jobs in batches of up to five pages, then uses remaining credits for one history request. "
                  : ""}
              {enabled.includes("JSearch") &&
                !state.settings.JSearchExpanded &&
                `JSearch requests up to ${state.settings.JSearchPages * 10} jobs using up to ${state.settings.JSearchPages} credits. `}
              {enabled.includes("Adzuna") &&
                (state.settings.AdzunaExpanded
                  ? "Expanded Adzuna can use today’s remaining budget on recent and older postings. " +
                    (f.q.trim()
                      ? "Only your typed keyword will be used. "
                      : "Saved IT topics are included. ")
                  : state.settings.AdzunaRecentFirst
                    ? `Adzuna checks the past day first and requests up to ${state.settings.AdzunaPages} pages including history. `
                    : state.settings.singleApiRequest
                      ? `Adzuna requests ${state.settings.AdzunaPageSize} results. `
                      : `Adzuna requests ${state.settings.AdzunaPageSize} results per page with a page limit of ${state.settings.AdzunaPages}. `)}
              Usage limits apply.
            </p>
          </div>
        )}
        <div className="filterGrid">
          <div className="double">
            {choice(
              "specialty",
              "IT specialty",
              Object.keys(specialties),
              "All information technology",
            )}
          </div>
          {choice(
            "min",
            "Minimum annual pay",
            salaries.map(String),
            "Any",
            salaries.map((x) => "$" + x / 1000 + "k+"),
          )}
          <label>
            Maximum annual pay ($)
            <input
              type="number"
              min="0"
              step="5000"
              placeholder="No limit"
              value={f.max}
              onChange={(e) => update({ max: e.target.value })}
            />
          </label>
          {fed ? (
            <>
              {choice("grade", "GS grade", grades)}
              {choice("level", "Experience", [...levels, "N/A"], "All levels")}
              <label className="double">
                Occupational series
                <select
                  value={
                    f.series &&
                    f.series !== "all" &&
                    !Object.hasOwn(occupations, f.series)
                      ? "other"
                      : f.series
                  }
                  onChange={(e) => update({ series: e.target.value })}
                >
                  <option value="">Any saved series</option>
                  <option value="all">All five IT series</option>
                  {Object.entries(occupations).map(([code, name]) => (
                    <option key={code} value={code}>
                      {code} — {name}
                    </option>
                  ))}
                  <option value="other">Other series…</option>
                </select>
              </label>
              {f.series &&
                f.series !== "all" &&
                !Object.hasOwn(occupations, f.series) && (
                  <label>
                    Other series code
                    <input
                      inputMode="numeric"
                      placeholder="Four digits"
                      value={f.series === "other" ? "" : f.series}
                      maxLength={4}
                      onChange={(e) =>
                        update({
                          series: e.target.value.replace(/\D/g, "") || "other",
                        })
                      }
                    />
                  </label>
                )}
              {choice("schedule", "Schedule", [
                "Full-time",
                "Part-time",
                "Intermittent",
                "Multiple schedules",
                "Shift work",
                "Job sharing",
                "N/A",
              ])}
              {choice("appointment", "Appointment", [
                "Permanent",
                "Multiple appointment types",
                "Temporary",
                "Term",
                "Seasonal",
                "Contract",
                "Internship",
                "N/A",
              ])}
              {choice("relocation", "Relocation", [
                "Authorized",
                "Not authorized",
                "N/A",
              ])}
              {choice("telework", "Telework", [
                "Eligible",
                "Not eligible",
                "N/A",
              ])}
            </>
          ) : (
            <>
              {choice("type", "Job type", [
                "Full-time",
                "Part-time",
                "Contract",
                "Internship",
              ])}
              {choice(
                "level",
                "Experience",
                [...levels, "N/A"],
                "All levels",
                levels.map((l, i) => l + " · " + ranges[i] + " years"),
              )}
              {choice("remote", "Workplace", ["Remote", "Hybrid", "On-site"])}
            </>
          )}
          <div className={fed ? "federalLocation" : "double"}>
            <label>
              Location
              <input
                type="search"
                placeholder="City, state or ZIP"
                value={f.location}
                onChange={(e) => {
                  wide(false);
                  update({ location: e.target.value });
                }}
              />
            </label>
          </div>
          {!fed && (
            <label>
              Radius (miles)
              <input
                type="number"
                min="0"
                placeholder="Any"
                value={f.distance}
                onChange={(e) => update({ distance: e.target.value })}
              />
            </label>
          )}
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={!!f.hideOld}
            onChange={(e) => update({ hideOld: e.target.checked ? "yes" : "" })}
          />
          Hide jobs over 1 week old
        </label>
        {fed && (
          <fieldset className="travelOptions">
            <legend>Are you willing to travel?</legend>
            <div>
              {Object.entries(travelOptions).map(([code, name]) => (
                <label key={code} className="check">
                  <input
                    type="checkbox"
                    checked={f.travelCodes.includes(code)}
                    onChange={(e) =>
                      update({
                        travelCodes: e.target.checked
                          ? [...f.travelCodes, code]
                          : f.travelCodes.filter((c) => c !== code),
                      })
                    }
                  />
                  {name} ({counts[code] || 0})
                </label>
              ))}
            </div>
            <p className="hint">
              “Not required” includes {counts.assumed || 0} postings with no
              travel details. Clear all to include uncategorized travel (
              {counts[""] || 0}).
              {f.travelCodes.length > 0 && (
                <>
                  {" "}
                  <button
                    className="link"
                    onClick={() => update({ travelCodes: [] })}
                  >
                    Clear travel
                  </button>
                </>
              )}
            </p>
          </fieldset>
        )}
        <p className="hint">
          {dateError
            ? "Maximum pay must be at least the minimum."
            : f.distance && !locate(map, f.location)
              ? "Enter a US city and state or ZIP code to measure distance."
              : "Pay ranges must overlap your selection. " +
                (fed
                  ? "N/A includes unlisted telework."
                  : "Radius uses approximate straight-line distance. Remote jobs without a city are excluded when a radius is set.")}
        </p>
        {notice && (
          <p role="status" className="mint" style={{ whiteSpace: "pre-line" }}>
            {notice}
          </p>
        )}
      </section>
      {fed && shortlist && (
        <section className="card pane">
          <div className="between">
            <h2>Federal shortlist · {proposals.length} candidates</h2>
            <button className="link" onClick={() => H(false)}>
              Close
            </button>
          </div>
          <div className="toolbar">
            <label>
              Minimum match (%)
              <input
                type="number"
                min={0}
                max={100}
                value={minimum}
                onChange={(e) => T(Math.max(0, Math.min(100, +e.target.value)))}
              />
            </label>
            <label>
              Maximum jobs
              <select value={size} onChange={(e) => K(+e.target.value)}>
                {[5, 10, 20, 50].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            {proposals.length > 0 && (
              <button
                className="btn primary"
                onClick={async () => {
                  const n = await run(() =>
                    request("shortlist", {
                      ids: proposals.map((x) => x.id),
                    }),
                  );
                  if (n == null) return;
                  update({ saved: "yes" });
                  B(
                    n +
                      " jobs added to your federal shortlist and application queue.",
                  );
                }}
              >
                <Check />
                Save {proposals.length} to shortlist
              </button>
            )}
          </div>
          <p>
            Ranked by match rating among new, unsubmitted results with no known
            expired deadline. {state.demo && "Scores use the sample profile."}{" "}
            Review eligibility and specialized experience before applying.
          </p>
          {!state.profiles.length ? (
            <button className="link" onClick={() => go("Master Resume")}>
              Upload and verify your master resume
            </button>
          ) : proposals.length ? (
            <JobBatch jobs={proposals}>
              {proposals.map((j) => (
                <div className="shortlistRow" key={j.id}>
                  <JobCheck job={j} />
                  <button className="result" onClick={() => open(j.id)}>
                    <span>
                      <b>
                        {j.sample ? "Sample · " : ""}
                        {j.title} · {j.company}
                      </b>
                      <small>
                        {j.grade} · {j.series} ·{" "}
                        {j.deadline
                          ? "Closes " + j.deadline
                          : "Deadline unknown"}
                      </small>
                    </span>
                    <span>
                      <span className="score">{j.report?.score}% match</span>
                      <PostingAge posted={j.posted} />
                    </span>
                  </button>
                  <ActionsButton job={j} open={open} />
                </div>
              ))}
            </JobBatch>
          ) : (
            <p>
              No new candidates. Adjust the threshold or reset your search
              filters.
            </p>
          )}
        </section>
      )}
      <section className="card recommendations searchResults">
        <div className="between">
          <h2>
            {results.length} {fed ? "federal" : "private"}{" "}
            {results.length === 1 ? "job" : "jobs"}
          </h2>
          {!hosted && (
            <label className="check">
              <input
                type="checkbox"
                checked={group}
                onChange={(e) => groupSet(e.target.checked)}
              />
              Group duplicate listings
              {group && allResults.length > results.length
                ? " · " + (allResults.length - results.length) + " grouped"
                : ""}
            </label>
          )}
          {choice(
            "sort",
            "Sort by",
            [
              "Best match",
              "Highest pay",
              "Newest",
              "Location",
              ...(fed
                ? ["Closing soon"]
                : ["Job type", ...(f.distance ? ["Distance"] : [])]),
            ],
            "",
          )}
        </div>
        <JobBatch jobs={results} shown={results.slice(0, limit)}>
          {results.slice(0, limit).map((j) => (
            <div key={j.id} className="listing">
              <JobCheck job={j} />
              <button onClick={() => open(j.id)} className="listingMain">
                <span className="logoBox initial">
                  {fed ? (
                    <Landmark size={20} />
                  ) : (
                    <BriefcaseBusiness size={20} />
                  )}
                </span>
                <span>
                  <b>{j.title}</b>
                  <Signals job={j} />
                  <AdzunaStatus job={j} />
                  <FederalApplication job={j} compact />
                  <Availability job={j} />
                  {j.source !== "Adzuna" && <small>{j.source}</small>}
                  {j.sample && <span className="sampleLabel">Sample</span>}
                  <small>
                    {j.company} · {j.location || "Location unlisted"}{" "}
                    {j.distance != null && " · " + j.distance + " mi"}
                  </small>
                  <small>
                    {(fed
                      ? [
                          j.series,
                          j.grade,
                          j.level &&
                            j.level !== "N/A" &&
                            (j.gradeBasis ? j.level + " (estimated)" : j.level),
                          j.schedule || j.employment,
                          j.appointment,
                          "Travel · " +
                            (travelOptions[travelCode(j)] ||
                              j.travel ||
                              "Unlisted") +
                            (j.assumedTravel ? " (default)" : ""),
                          j.telework && "Telework " + j.telework,
                          j.deadline && "Closes " + j.deadline,
                        ]
                      : [
                          ...new Set([
                            j.employment,
                            j.source === "Adzuna" &&
                              j.appointment !== "N/A" &&
                              j.appointment,
                            j.mode,
                            experience(j),
                          ]),
                        ]
                    )
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </span>
              </button>
              <span className="listingPay">
                <Pay job={j} />
                {j.source === "Adzuna" && (
                  <a
                    className="adzuna"
                    href="https://www.adzuna.com/"
                    target="_blank"
                    rel="noreferrer"
                  >
                    Adzuna
                  </a>
                )}
              </span>
              <button className="link" onClick={() => open(j.id)}>
                {j.report?.score != null ? (
                  <span className="score">{j.report.score}% match</span>
                ) : issueOf(j) ? (
                  <span className="postingAge" title={issueOf(j)}>
                    Check description
                  </span>
                ) : (
                  "Review"
                )}
                {scoreWarning(j) && (
                  <small className="postingAge">{scoreWarning(j)}</small>
                )}
                <PostingAge posted={j.posted} />
              </button>
              <div className="listingActions">
                <ActionsButton job={j} open={open} />
                <button
                  className={"icon " + (j.saved ? "mint" : "")}
                  aria-label={j.saved ? "Remove bookmark" : "Bookmark job"}
                  onClick={() => save(j)}
                >
                  <Bookmark fill={j.saved ? "currentColor" : "none"} />
                </button>
              </div>
            </div>
          ))}
        </JobBatch>
        {!results.length && (
          <div className="empty">
            No matching IT jobs. Reset filters, add a posting, or search a
            source.
          </div>
        )}
        {results.length > limit && (
          <button className="btn more" onClick={() => N(limit + 30)}>
            Show more
          </button>
        )}
      </section>
    </>
  );
}
