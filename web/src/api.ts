// Shared vocabulary for screens and storage. The build mode determines whether a request
// crosses the loopback connection or stays in this browser.
export const hosted = import.meta.env.MODE === "site";
export type Data = Record<string, any>;
export type Job = Data & {
  id: number;
  title: string;
  company: string;
  location: string;
  mode: string;
  status: string;
  salary: string;
  source: string;
  saved: boolean;
  stamp: string;
  applied: string;
  drafts: Record<string, Data>;
  history: Data[];
  answers: Data[];
  report: Data | null;
};
export interface State {
  catalog?: { after: number; until: number; key: string; reset: boolean };
  retiredCount?: number;
  jobVersion?: string;
  jobs: Job[];
  revisions?: Data[];
  settings: Data;
  profiles: Data[];
  autofillUpdates?: Data;
  activity: Data[];
  files: Data[];
  answers: Data[];
  statuses: string[];
  demo: boolean;
  preview: boolean;
  desktop?: { startup: boolean | null } | null;
  paired: boolean;
}
// Keep the same path and payload in both modes. Desktop routes live in server/main.py and the
// site dispatches to browserStore.localRequest.
export async function request(
  path: string,
  body?: any,
  method?: string,
  file = false,
  cursor?: string,
) {
  if (hosted)
    return (await import("./browserStore")).localRequest(path, body, method);
  const form = body instanceof FormData;
  const r = await fetch("/api/" + path, {
    method: method ?? (body !== undefined ? "POST" : "GET"),
    headers: {
      "X-JobForge": "1",
      ...(cursor !== undefined ? { "X-JobForge-Catalog": cursor } : {}),
      ...(!form && body !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
    },
    body: form ? body : JSON.stringify(body),
  });
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))).detail;
    throw Error(
      Array.isArray(d)
        ? d.map((x) => x.loc.slice(1).join(" ") + " " + x.msg).join(", ")
        : d || "Request failed. Check the local service.",
    );
  }
  if (file) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download =
      r.headers.get("content-disposition")?.split('"')[1] || "JobForge";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    return;
  }
  return r.json();
}
export type Run = (
  fn: () => Promise<any>,
  message?: string,
  refresh?: boolean,
) => Promise<any>;
export function day(d: Date) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
}
export const labelDate = (d: string) =>
  new Date(d).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
export const rank = (a: Job, b: Job) =>
  (b.report?.score ?? -1) - (a.report?.score ?? -1);

// Use the saved threshold when deciding which jobs belong on the Recommended page.
export function recommended(j: Job, threshold: number) {
  return (
    // Shared by Overview, Recommended Jobs and its match insights. An
    // excerpt can score 100% while omitting mandatory qualifications.
    (j.source !== "Adzuna" || !!j.fullDescription) &&
    !j.applied &&
    !["Applied", "Archived", "Rejected", "Withdrawn"].includes(j.status) &&
    j.report?.score != null &&
    j.report.nearby === true &&
    !j.report.criticalGaps?.length &&
    j.report.score >= threshold
  );
}
