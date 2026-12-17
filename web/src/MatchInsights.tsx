// Summarize recurring gaps across a set of jobs. The panel explains patterns without changing
// any individual match.
import { useState } from "react";
import { type Data, type Job, recommended } from "./api";

type Metric = { name: string; count: number; points: number; example: Job };
const advice: Record<string, string> = {
  Skills:
    "Check the repeated skills against your experience. Add only tools you have used to your verified skills list.",
  Required:
    "Compare the posting’s actual requirements with your work bullets. Correct any unrelated text in Review extracted fields.",
  Experience:
    "Show dates, duties and scope in each relevant role. Text overlap cannot establish years of experience or federal grade equivalence.",
  Preferred: "Document relevant optional qualifications if you have them.",
  Education:
    "Check that your degrees, fields of study and credentials are listed accurately.",
  Salary: "Check the posted pay range and your minimum salary preference.",
  Location: "Check your home city, commute radius and remote preferences.",
};

// Aggregate repeated findings so an applicant can see which skills are worth checking across
// postings.
function summarize(jobs: Job[], weights: Data) {
  const losses = new Map<string, Metric>(),
    gaps = new Map<string, Metric>(),
    checks = new Map<string, Metric>();
  function add(map: Map<string, Metric>, name: string, job: Job, points = 0) {
    const current = map.get(name) ?? {
      name,
      count: 0,
      points: 0,
      example: job,
    };
    current.count++;
    current.points += points;
    map.set(name, current);
  }
  for (const job of jobs) {
    const report = job.report!;
    const scores = report.scores as Record<string, number>;
    const total = Object.keys(scores).reduce(
      (sum, key) => sum + (weights[key] || 0),
      0,
    );
    for (const [name, value] of Object.entries(scores)) {
      const points = ((100 - value) * weights[name]) / total;
      if (points > 0 && Number.isFinite(points)) add(losses, name, job, points);
    }
    for (const skill of new Set<string>(report.skillGaps || []))
      add(gaps, skill, job);
    const labels = new Set<string>();
    for (const flag of report.flags as string[]) {
      if (flag.startsWith("Confirm "))
        labels.add(flag.split(" · ")[0].slice(8));
      else if (flag.startsWith("Review ") && job.federal)
        labels.add("federal hiring path");
    }
    for (const name of labels) add(checks, name, job);
  }
  const ranked = (map: Map<string, Metric>) =>
    Array.from(map.values()).sort(
      (a, b) =>
        b.points - a.points ||
        b.count - a.count ||
        a.name.localeCompare(b.name),
    );
  return { losses: ranked(losses), gaps: ranked(gaps), checks: ranked(checks) };
}

export function MatchInsights({
  jobs,
  settings,
  open,
}: {
  jobs: Job[];
  settings: Data;
  open: (id: number) => void;
}) {
  const [sector, choose] = useState("All");
  const [expanded, toggle] = useState(false);
  const scored = jobs.filter(
    (j) =>
      recommended(j, 0) &&
      (sector === "All" || j.federal === (sector === "Federal")),
  );
  const low = scored.filter((j) => j.report!.score < settings.threshold);
  const { losses, gaps, checks } = summarize(
    expanded ? low : [],
    settings.weights,
  );
  function list(heading: string, items: Metric[]) {
    return (
      <section>
        <h3>{heading}</h3>
        {!items.length && <p className="hint">None found</p>}
        {items.slice(0, 6).map((item) => (
          <button
            className="insightRow"
            key={item.name}
            onClick={() => open(item.example.id)}
            title={"View example at " + item.example.company}
          >
            <span>{item.name}</span>
            <b>
              {item.points
                ? (item.points / low.length).toFixed(1) + " pts"
                : item.count + " " + (item.count === 1 ? "job" : "jobs")}
            </b>
          </button>
        ))}
      </section>
    );
  }
  return (
    <details
      className="card pane matchInsights"
      onToggle={(e) => toggle(e.currentTarget.open)}
    >
      <summary>Why are my matches low?</summary>
      <div className="between">
        <p>
          <strong>
            {low.length} of {scored.length}
          </strong>{" "}
          scored jobs below {settings.threshold}% with current filters.
        </p>
        <select
          aria-label="Analyze job sector"
          value={sector}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="All">All sectors</option>
          <option>Private</option>
          <option>Federal</option>
        </select>
      </div>
      {low.length > 0 && (
        <>
          <p className="hint">
            Points show the average shortfall from 100 across these jobs, using
            your weights and each posting’s available criteria. Select a row to
            see an example.
          </p>
          <div className="insightGrid">
            {list("Score shortfall", losses)}
            {list("Missing skill evidence", gaps)}
            {list("Checks to review", checks)}
          </div>
          {losses.length > 0 && (
            <p>
              <strong>{losses[0].name}</strong> accounts for the largest average
              shortfall. {advice[losses[0].name]}
            </p>
          )}
          <p className="hint">
            Checks carry no point deduction. “Confirm eligibility” does not
            reduce your match score. Checks can prompt a review even on a strong
            match. A requirement mentioned in a check can also appear in scored
            text.
          </p>
        </>
      )}
      {!scored.length && (
        <p className="hint">
          No scored jobs in this selection. Check your filters and verified
          master resume.
        </p>
      )}
    </details>
  );
}
