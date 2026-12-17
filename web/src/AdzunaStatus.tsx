// Explain how complete the Adzuna listing is. An excerpt can leave qualifications unknown until
// more description text becomes available.
import type { Job } from "./api";

export function AdzunaStatus({ job }: { job: Job }) {
  if (job.source !== "Adzuna") return null;
  const state = job.fullDescription
    ? "full"
    : job.enrichment?.reason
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
      title={job.enrichment?.reason || job.enrichment?.source}
    >
      {labels[state]}
    </span>
  );
}
