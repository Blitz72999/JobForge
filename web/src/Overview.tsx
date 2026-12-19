// Dashboard components turn the current workspace into job lists, charts and application
// stages. Job actions lead back to the shared selection in App.
import { Signals, Pay } from "./Openings";
import { JobBatch, JobCheck } from "./JobBatch";
import { Availability } from "./ExpirationControls";
import { FederalApplication } from "./FederalApplication";
import { AdzunaStatus } from "./AdzunaStatus";
import { ActionsButton } from "./JobTools";
import { SearchCredits } from "./SearchCredits";
import { PostingAge } from "./PostingAge";
import { useState } from "react";
import {
  BriefcaseBusiness,
  Send,
  UsersRound,
  ArrowUpRight,
  ArrowRight,
  Bookmark,
  ChevronRight,
  ChevronDown,
  MapPin,
  Target,
  CalendarDays,
  Building2,
  House,
  Blend,
} from "lucide-react";
import { hosted, day, rank, recommended, type Job, type State } from "./api";

function Logo({ company: c }: { company: string }) {
  const logos: Record<string, React.ReactNode> = {
    Microsoft: (
      <svg viewBox="0 0 24 24">
        {["#f25022", "#7fba00", "#00a4ef", "#ffb900"].map((v, i) => (
          <rect
            key={v}
            x={(i % 2) * 12 + 1}
            y={Math.floor(i / 2) * 12 + 1}
            width="10.5"
            height="10.5"
            fill={v}
          />
        ))}
      </svg>
    ),
    Google: (
      <svg viewBox="0 0 24 24">
        <path
          fill="#4285f4"
          d="M22.6 12.3q0-1.3-.2-2.2H12v4.3h6a5.2 5.2 0 0 1-2.3 3.4v2.8h3.6c2.1-2 3.3-4.8 3.3-8.3"
        />
        <path
          fill="#34a853"
          d="M12 23q4.5 0 7.3-2.4l-3.6-2.8a6.6 6.6 0 0 1-10-3.5H2v2.9A11 11 0 0 0 12 23"
        />
        <path
          fill="#fbbc05"
          d="M5.7 14.3a7 7 0 0 1 0-4.6V6.8H2a11 11 0 0 0 0 10.4z"
        />
        <path
          fill="#ea4335"
          d="M12 5.3c1.7 0 3.2.6 4.4 1.8L19.6 4A11 11 0 0 0 2 6.8l3.7 2.9A6.7 6.7 0 0 1 12 5.3"
        />
      </svg>
    ),
    Amazon: (
      <svg viewBox="0 0 28 28">
        <text x="7" y="19" fontWeight="bold" fontFamily="Arial" fontSize="26">
          a
        </text>
        <path
          d="M3 20Q12 28 24 21M21 21l4-1-1 4"
          fill="none"
          stroke="#f90"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      </svg>
    ),
    Spotify: (
      <svg viewBox="0 0 24 24">
        <circle cx="12" cy="12" r="12" fill="#1ed760" />
        <path
          d="M5 8Q12 5.8 19 9M6 12q6-2 12 1M7 16q5-1.5 10 1"
          fill="none"
          stroke="#141414"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </svg>
    ),
  };
  return (
    <span className={"logoBox " + (!logos[c] ? "initial" : "")}>
      {logos[c] || c[0]}
    </span>
  );
}
export function JobList({
  jobs,
  open,
  save,
  tracker = false,
  results = jobs,
}: {
  jobs: Job[];
  open: (id: number) => void;
  save: (j: Job) => void;
  tracker?: boolean;
  results?: Job[];
}) {
  return jobs.length ? (
    <JobBatch jobs={results} shown={jobs}>
      <div className="jobs">
        {jobs.map((j) => {
          const Icon =
            j.mode === "Remote"
              ? House
              : j.mode === "Hybrid"
                ? Blend
                : Building2;
          return (
            <div className="jobRow" key={j.id}>
              <JobCheck job={j} />
              <button className="jobTitle" onClick={() => open(j.id)}>
                <Logo company={j.company} />
                <span>
                  <b>{j.title}</b>
                  <AdzunaStatus job={j} />
                  <FederalApplication job={j} compact />
                  <Availability job={j} />
                  <small>
                    {j.sample ? "Sample · " : ""}
                    {j.company}
                  </small>
                </span>
              </button>
              <span className="place">
                <MapPin size={15} />
                {j.location || "Unspecified"}
              </span>
              <span className="mode">
                {j.mode && (
                  <>
                    <Icon size={15} />
                    {j.mode}
                  </>
                )}
              </span>
              <span className="pay">
                {tracker ? j.status : <Pay job={j} empty="Not listed" />}
                <Signals job={j} />
              </span>
              <span>
                {j.report?.score != null ? (
                  <span
                    className={"score " + (j.report.score < 75 ? "lower" : "")}
                  >
                    {j.report.score}% match
                  </span>
                ) : (
                  <small>Unscored</small>
                )}
                <PostingAge posted={j.posted} />
              </span>
              <div className="actions">
                <ActionsButton job={j} open={open} />
                <button
                  className={"icon " + (j.saved ? "mint" : "")}
                  aria-label={j.saved ? "Remove bookmark" : "Bookmark job"}
                  onClick={() => save(j)}
                >
                  <Bookmark fill={j.saved ? "currentColor" : "none"} />
                </button>
                <button
                  className="icon"
                  aria-label="View job"
                  onClick={() => open(j.id)}
                >
                  <ChevronRight />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </JobBatch>
  ) : (
    <div className="empty">
      No matching jobs. Import a posting or adjust your filters.
    </div>
  );
}
function path(vals: number[], w: number, h: number, max: number) {
  const pts = vals.map((v, i) => [
    (w * i) / (vals.length - 1),
    h - (v / max) * h,
  ]);
  return pts
    .map(([x, y], i) => {
      if (!i) return "M0 " + y;
      const [px, py] = pts[i - 1],
        dx = (x - px) * 0.42;
      return (
        "C" +
        (px + dx) +
        " " +
        py +
        " " +
        (x - dx) +
        " " +
        y +
        " " +
        x +
        " " +
        y
      );
    })
    .join(" ");
}
function Curve({
  vals,
  id,
  max,
  small = false,
}: {
  vals: number[];
  id: string;
  max: number;
  small?: boolean;
}) {
  const d = path(vals, 600, 180, max);
  return (
    <svg viewBox="0 0 600 180" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop
            offset="0"
            stopColor="currentColor"
            stopOpacity={small ? 0.29 : 0.23}
          />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={d + " L600 180 L0 180Z"} fill={"url(#" + id + ")"} />
      <path
        d={d}
        stroke="currentColor"
        strokeWidth={small ? 1.9 : 2.6}
        fill="none"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}
const colors = ["var(--mint)", "var(--violet)", "var(--blue)", "var(--amber)"];
// Build the chart from the selected data series. Keep the display calculations separate from
// the underlying records.
function Chart({
  dates,
  counts,
  sent,
}: {
  dates: string[];
  counts: number[];
  sent: number[];
}) {
  const [hover, set] = useState<number | null>(null);
  const max = Math.max(4, Math.ceil(Math.max(...counts, ...sent) / 4) * 4);
  return (
    <div
      className="plot"
      onPointerLeave={() => set(null)}
      onPointerMove={(e) => {
        let r = e.currentTarget.getBoundingClientRect();
        set(
          Math.max(
            0,
            Math.min(
              dates.length - 1,
              Math.round(((e.clientX - r.x) / r.width) * (dates.length - 1)),
            ),
          ),
        );
      }}
    >
      {[4, 3, 2, 1, 0].map((v) => (
        <div className="gridLine" key={v} style={{ bottom: 25 * v + "%" }}>
          <span>{(v * max) / 4}</span>
        </div>
      ))}
      {dates.map((x, i) =>
        i % Math.ceil(dates.length / 7) === 0 ? (
          <span
            key={x}
            className="xaxis"
            style={{ left: (i * 100) / (dates.length - 1) + "%" }}
          >
            {new Date(x + "T12:00").toLocaleDateString("en-US", {
              day: "numeric",
              month: "short",
            })}
          </span>
        ) : null,
      )}
      {[counts, sent].map((vals, i) => (
        <div key={i} style={{ color: colors[i] }}>
          <Curve id={"main" + i} vals={vals} max={max} />
          <span
            className="dot"
            style={{
              left:
                ((hover ?? dates.length - 1) * 100) / (dates.length - 1) + "%",
              bottom: (vals[hover ?? dates.length - 1] / max) * 100 + "%",
            }}
          />
        </div>
      ))}
      {hover != null && (
        <div
          className="hair"
          style={{ left: (hover * 100) / (dates.length - 1) + "%" }}
        >
          <div style={{ right: hover > dates.length / 2 ? 8 : "auto" }}>
            {dates[hover]}
            <br />
            {counts[hover]} discovered
            <br />
            {sent[hover]} applied
          </div>
        </div>
      )}
    </div>
  );
}
// Group the application stages for the dashboard so users can follow progress from the
// overview.
function Pipeline({ jobs }: { jobs: Job[] }) {
  const submitted = jobs.filter((j) => j.applied);
  const nums = ["Applied", "Interviewing", "Assessment", "Offer", "Closed"].map(
    (v, i) =>
      submitted.filter((j) =>
        i === 4
          ? !["Applied", "Interviewing", "Assessment", "Offer"].includes(
              j.status,
            )
          : j.status === v,
      ).length,
  );
  let start = 0;
  const palette = [colors[2], colors[1], colors[3], colors[0], "var(--gray)"];
  return (
    <section className="card pipeline">
      <h2>Application pipeline</h2>
      <div className="ringWrap">
        <div className="ring">
          <svg viewBox="0 0 120 120">
            <circle
              cx="60"
              cy="60"
              r="50"
              fill="none"
              stroke="var(--line)"
              strokeWidth="12"
            />
            {nums.map((n, i) => {
              const arc = (n / (submitted.length || 1)) * 100;
              start += arc;
              return n ? (
                <circle
                  key={i}
                  cx="60"
                  cy="60"
                  r="50"
                  transform="rotate(-90 60 60)"
                  pathLength="100"
                  strokeDasharray={Math.max(0.1, arc - 0.9) + " 100"}
                  strokeDashoffset={arc - start}
                  fill="none"
                  stroke={palette[i]}
                  strokeWidth="12"
                />
              ) : null;
            })}
          </svg>
          <div>
            <strong>{submitted.length}</strong>
            <small>Total</small>
          </div>
        </div>
        <div className="key">
          {["Applied", "Interviewing", "Assessment", "Offers", "Closed"].map(
            (v, i) => (
              <div key={v}>
                <i style={{ background: palette[i] }} />
                {v}
                <b>{nums[i]}</b>
              </div>
            ),
          )}
        </div>
      </div>
    </section>
  );
}
export function Overview({
  allJobs,
  state,
  go,
  open,
  save,
}: {
  allJobs: Job[];
  state: State;
  go: (s: string) => void;
  open: (id: number) => void;
  save: (j: Job) => void;
}) {
  const [range, set] = useState(14);
  const dates = Array.from({ length: Math.max(14, range) }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i - Math.max(14, range) + 1);
    return day(d);
  });
  const jobs = state.jobs;
  const best = jobs
    .filter((j) => recommended(j, state.settings.threshold))
    .sort(rank);
  const sets = [
    jobs,
    best,
    allJobs.filter((j) => j.applied),
    allJobs.filter((j) => j.status === "Interviewing"),
  ];
  const series = sets.map((set, i) =>
    dates.map(
      (d) =>
        set.filter((j) => (i >= 2 ? j.applied : day(new Date(j.stamp))) === d)
          .length,
    ),
  );
  return (
    <>
      <div className="stats">
        {["Jobs discovered", "Top matches", "Applications", "Interviews"].map(
          (title, i) => {
            const Icon = [BriefcaseBusiness, Target, Send, UsersRound][i];
            const vals = series[i].slice(-14);
            const current = vals.slice(-7).reduce((a, b) => a + b, 0);
            return (
              <button
                className="card stat"
                key={title}
                style={{ color: colors[i] }}
                onClick={() =>
                  go(
                    [
                      "Application Tracker",
                      "Recommended Jobs",
                      "Application Tracker",
                      "Interviews",
                    ][i],
                  )
                }
              >
                <div className="statName">
                  <span>
                    <Icon size={18} />
                  </span>
                  <label>{title}</label>
                </div>
                <strong>{sets[i].length}</strong>
                <div className="trend">
                  <span>
                    {current > 0 ? <ArrowUpRight size={15} /> : null}
                    {current > 0 ? "+" : ""}
                    {current}
                  </span>{" "}
                  this week
                </div>
                <div className="spark">
                  <Curve
                    vals={vals}
                    max={Math.max(1, ...vals)}
                    id={"spark" + i}
                    small
                  />
                </div>
              </button>
            );
          },
        )}
      </div>
      {!hosted &&
        ["JSearch", "Adzuna"]
          .filter((name) => state.settings[name])
          .map((name) => (
            <SearchCredits
              key={name}
              name={name}
              settings={state.settings}
              manage={() => go("Job Source Settings")}
            />
          ))}
      <div className="charts">
        <section className="card activity">
          <div className="between">
            <h2>Job activity</h2>
            <label className="selectRange">
              <CalendarDays size={14} />
              Last {range} days
              <ChevronDown size={14} />
              <select
                aria-label="Activity period"
                value={range}
                onChange={(e) => set(+e.target.value)}
              >
                {[7, 14, 30].map((n) => (
                  <option key={n} value={n}>
                    Last {n} days
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="legend">
            <i style={{ background: colors[0] }} />
            Jobs discovered
            <i style={{ background: colors[1] }} />
            Applications
          </div>
          <Chart
            dates={dates.slice(-range)}
            counts={series[0].slice(-range)}
            sent={series[2].slice(-range)}
          />
        </section>
        <Pipeline jobs={allJobs} />
      </div>
      <section className="card recommendations">
        <div className="between">
          <h2>Recently added jobs</h2>
          <button className="link" onClick={() => go("Application Tracker")}>
            View all <ArrowRight size={16} />
          </button>
        </div>
        <JobList jobs={jobs.slice(0, 5)} open={open} save={save} />
      </section>
    </>
  );
}
