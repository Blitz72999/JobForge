// Bell acknowledgments are local to this browser profile. Keep only job and
// event identifiers here, separate from the application status and due date.
import { useEffect, useState } from "react";
import { day, type Job } from "./api";

const storageKey = "jobforge-read-notices";
function read() {
  try {
    const ids = JSON.parse(localStorage.getItem(storageKey) || "[]");
    return new Set<string>(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set<string>();
  }
}
function reviewKey(j: Job) {
  // Re-entering Ready for review creates a new event, even for the same job.
  return JSON.stringify([
    j.id,
    j.stamp,
    "review",
    j.history?.length,
    j.reviewPackageAt || j.history?.at(-1)?.stamp,
  ]);
}
function dueKey(j: Job) {
  return JSON.stringify([j.id, j.stamp, "due", j.followup]);
}
export function useNotices(
  jobs: Job[] | undefined,
  viewed: number | undefined,
) {
  const [seen, setSeen] = useState(read);
  const today = day(new Date());
  const due: Job[] = [],
    ready: Job[] = [];
  const active = new Set<string>();
  for (const j of jobs || []) {
    const follow = j.followup && j.followup <= today;
    const review = j.status === "Ready for review";
    if (follow) active.add(dueKey(j));
    if (review) active.add(reviewKey(j));
    if (follow && !seen.has(dueKey(j))) due.push(j);
    else if (review && !seen.has(reviewKey(j))) ready.push(j);
  }
  const details = jobs?.find((j) => j.id === viewed);
  const event =
    details?.status === "Ready for review" ? reviewKey(details) : undefined;
  useEffect(() => {
    if (event && !seen.has(event)) setSeen(new Set([...seen, event]));
  }, [event, seen]);
  useEffect(() => {
    if (!jobs) return;
    // Discard obsolete dates and deleted jobs. A future follow-up should
    // appear even if an earlier reminder on the same job was dismissed.
    const keep = [...seen].filter((id) => active.has(id));
    if (keep.length !== seen.size) setSeen(new Set(keep));
    try {
      localStorage.setItem(storageKey, JSON.stringify(keep));
    } catch {
      /* In-memory read state still works. */
    }
  }, [seen, jobs, today]);
  return {
    notices: [...due, ...ready],
    due: new Set(due.map((j) => j.id)),
    clearAll: () => setSeen(active),
    acknowledge: (j: Job) =>
      setSeen(
        new Set([
          ...seen,
          ...[dueKey(j), reviewKey(j)].filter((id) => active.has(id)),
        ]),
      ),
  };
}
