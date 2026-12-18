// Explain how complete the Adzuna listing is. An excerpt can leave qualifications unknown until
// more description text becomes available.
import type { Job } from "./api";

export function AdzunaStatus({ job }: { job: Job }) {
  if (job.source !== "Adzuna") return null;
  const state = job.fullDescription
    ? "full"
    : job.enrichment?.reason || job.employerCheck?.state === "review"
      ? "review"
      : "partial";
  const labels = {
    full: "Full description",
    review: "Needs review",
    partial: "Partial description",
  };
  return (
    <span
      className={"descriptionStatus " + state}
      title={
        job.enrichment?.source ||
        job.employerCheck?.reason ||
        job.enrichment?.reason
      }
    >
      {state === "partial" && job.employerCheck?.state === "deferred"
        ? "Partial · source cooldown"
        : state === "partial" &&
            job.employerCheck?.attempts &&
            job.employerCheck?.after
          ? job.employerCheck.attempts >= 3
            ? "Partial · checks exhausted"
            : "Partial · retry scheduled"
          : labels[state]}
    </span>
  );
}
