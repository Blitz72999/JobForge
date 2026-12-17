// Browser counterpart of server/expiration.py. Derive availability from dates and observations
// before evaluating cleanup eligibility.
import { day, type Job, type State, type Data } from "./api";
import { manualFields, resetPreview } from "./jobReview";
import boards from "../../server/boards.json";

export const defaults = {
  possibleDays: 30,
  retentionDays: 30,
  hidePossible: false,
  autoCleanup: true,
};
export function validDays(value: number) {
  return Number.isInteger(value) && value >= 1 && value <= 3650;
}
const dateOnly = (value?: string) => {
  const date = value?.slice(0, 10);
  return date &&
    /^\d{4}-\d\d-\d\d$/.test(date) &&
    Number.isFinite(Date.parse(date)) &&
    new Date(date).toISOString().slice(0, 10) === date
    ? date
    : "";
};
const age = (from: string, today: string) =>
  Math.max(0, (Date.parse(today) - Date.parse(from)) / 86400000);

// The offline workspace has no Windows service. Keep the same local calendar
// boundaries and source evidence as server/expiration.py.
export function availability(j: Job, s: Data, today = day(new Date())) {
  const deadline =
    !j.sourceFields ||
    j.manualEntry ||
    j.sourceFields.includes("deadline") ||
    manualFields(j).includes("deadline")
      ? dateOnly(j.deadline)
      : "";
  const gone = dateOnly(j.delistedOn);
  const closed = [gone, deadline].filter(Boolean).sort()[0];
  if (closed) {
    if (closed === gone || closed < today)
      return {
        label: "Expired",
        reason:
          (closed === gone
            ? "Missing from two complete board refreshes since "
            : "Closed on ") + closed,
        due: age(closed, today) >= s.retentionDays,
      };
    return { label: "Active", reason: "Closes on " + closed, due: false };
  }
  if (j.boardMisses === 1)
    return {
      label: "Possibly expired",
      reason:
        "Missing from one complete board refresh. Waiting for a second check.",
      due: false,
    };
  const posted = dateOnly(j.posted);
  const start = posted || dateOnly(day(new Date(j.stamp))) || today;
  const seen =
    dateOnly(j.boardSeen) ||
    (!j.manualEntry &&
    j.requisition &&
    ["Greenhouse", "Lever", "SmartRecruiters", "Ashby"].includes(j.source)
      ? dateOnly(day(new Date(j.stamp)))
      : "");
  const days = age(seen >= start ? seen : start, today);
  const due = days > s.possibleDays + s.retentionDays;
  const basis =
    seen >= start
      ? "last confirmed on the board"
      : posted
        ? "posting"
        : "import";
  return {
    label: due
      ? "Expired (estimated)"
      : days > s.possibleDays
        ? "Possibly expired"
        : "Active",
    reason: days + " days since " + basis + ". No confirmed closing date.",
    due,
  };
}

// Track returns and absences across board checks so a single missing result is distinguishable
// from repeated misses.
export function observe(
  jobs: Job[],
  inventories: Map<string, { ids: Set<string>; complete: boolean }>,
) {
  const today = day(new Date());
  for (const j of jobs) {
    if (
      j.manualEntry ||
      !j.requisition ||
      manualFields(j).includes("requisition")
    )
      continue;
    const line =
      j.listingBoard ||
      Object.entries(boards).find(
        ([line, company]) =>
          line.split(" ")[0] === j.source && j.company === company,
      )?.[0];
    const board = inventories.get(line);
    if (!board) continue;
    if (board.ids.has(j.requisition))
      Object.assign(j, {
        listingBoard: line,
        boardSeen: today,
        boardMisses: 0,
        delistedOn: "",
      });
    else if (board.complete && !j.delistedOn) {
      j.listingBoard = line;
      j.boardMisses = (j.boardMisses || 0) + 1;
      if (j.boardMisses >= 2) j.delistedOn = today;
    }
  }
}

// Separate protected jobs from removal candidates for the preview and cleanup paths.
export function cleanupPlan(state: State) {
  const today = day(new Date());
  const jobs = state.jobs.filter(
    (j) => availability(j, state.settings, today).due,
  );
  const plan = resetPreview({ ...state, jobs });
  return { ...plan, protected: plan.kept };
}

export function clean(state: State, token?: string) {
  const plan = cleanupPlan(state);
  if (token !== undefined && plan.token !== token)
    throw Error("Your job list changed. Preview cleanup again.");
  if (plan.remove) state.jobs = state.jobs.filter((j) => !plan.ids.has(j.id));
  return {
    removed: plan.remove,
    protected: plan.protected,
    message: `Expired jobs · ${plan.remove} removed · ${plan.protected} protected`,
  };
}

export function listingVisible(j: Job, filter: string, hidePossible: boolean) {
  const label = j.expiry?.label || "Active";
  if (filter === "all") return true;
  if (filter === "expired") return label.startsWith("Expired");
  if (filter === "possible") return label === "Possibly expired";
  return (
    label === "Active" ||
    (filter === "default" && !hidePossible && label === "Possibly expired")
  );
}
