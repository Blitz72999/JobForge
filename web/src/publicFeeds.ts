// Read browser-accessible employer boards, then convert different provider fields to the job
// shape expected by browserStore.
import { type Job } from "./api";
import { normalize } from "./localMatch";
import { categories } from "./discovery";

import boards from "../../server/boards.json";
import type { Data } from "./api";

// Read untrusted markup in an inert template. Never mount the source nodes.
function plain(raw: string) {
  const node = document.createElement("template");
  node.innerHTML = raw
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/<br\s*\/?>|<\/(?:p|li|div|h\d)>/gi, "\n");
  return (node.content.textContent || "").trim().slice(0, 48000);
}
async function read(url: string, timeout = 25000) {
  const r = await fetch(url, {
    credentials: "omit",
    referrerPolicy: "no-referrer",
    redirect: "error",
    signal: AbortSignal.timeout(timeout),
  });
  if (!r.ok) throw Error(String(r.status));
  return r.json();
}
const smart = "https://api.smartrecruiters.com/v1/companies/";
function fields(source: string, a: Data): Data {
  if (source === "Lever")
    return {
      location: a.categories?.location,
      country: a.country,
      url: a.hostedUrl,
      employment: a.categories?.commitment,
      mode: a.workplaceType,
      posted: a.createdAt
        ? new Date(a.createdAt).toISOString().slice(0, 10)
        : "",
      description: plain(
        [
          a.description || a.descriptionPlain,
          ...(a.lists || []).map((v: Data) => v.text + "\n" + v.content),
          a.additional || a.additionalPlain,
        ].join("\n"),
      ),
    };
  if (source === "Ashby") {
    const sites: Data[] = [a, ...(a.secondaryLocations || [])];
    const countries = sites.map(
      (s) => s.address?.postalAddress?.addressCountry,
    );
    return {
      location: sites
        .map((s) => s.location)
        .filter(Boolean)
        .join("; "),
      country:
        countries.find((c) => /^(us|usa|united states)$/i.test(c)) ||
        (sites.length === 1 ? countries[0] : ""),
      url: a.jobUrl,
      posted: a.publishedAt?.slice(0, 10),
      description: a.descriptionPlain?.slice(0, 48000),
      salary: a.compensation?.compensationTierSummary,
      mode: a.workplaceType,
      employment: a.employmentType,
    };
  }
  return {
    location: a.location?.name,
    url: a.absolute_url,
    posted: a.first_published?.slice(0, 10),
    description: plain(a.content || ""),
  };
}
// Collect selected boards while retaining results and errors per source.
export async function pullBoards(existing: Job[]) {
  const postings: Data[] = [];
  const inventories = new Map<
    string,
    { ids: Set<string>; complete: boolean }
  >();
  const errors: string[] = [];
  const counts = new Map<string, number>();
  const known = new Map(
    existing
      .filter((j) => j.source === "SmartRecruiters")
      .map((j) => [j.requisition, j]),
  );
  await Promise.all(
    Object.entries(boards).map(async ([line, company]) => {
      const [source, slug] = line.split(" ");
      const urls: Record<string, string> = {
        Greenhouse:
          "https://boards-api.greenhouse.io/v1/boards/" +
          slug +
          "/jobs?content=true",
        Lever: "https://api.lever.co/v0/postings/" + slug + "?mode=json",
        Ashby:
          "https://api.ashbyhq.com/posting-api/job-board/" +
          slug +
          "?includeCompensation=true",
        SmartRecruiters: smart + slug + "/postings?limit=100",
      };
      try {
        const data = await read(urls[source]);
        const jobs =
          source === "Lever"
            ? data
            : source === "SmartRecruiters"
              ? data.content
              : data.jobs;
        if (!Array.isArray(jobs)) throw Error();
        let complete = true;
        if (source === "SmartRecruiters") {
          let offset = jobs.length;
          const seen = new Set(jobs.map((j: Data) => j.id));
          while (offset < Number(data.totalFound)) {
            try {
              if (!offset) throw Error();
              const next = await read(urls[source] + "&offset=" + offset);
              if (
                Number(next.offset ?? offset) !== offset ||
                !Array.isArray(next.content)
              )
                throw Error();
              const fresh = next.content.filter((j: Data) => !seen.has(j.id));
              if (!fresh.length) throw Error();
              for (const j of fresh) {
                seen.add(j.id);
                jobs.push(j);
              }
              offset += next.content.length;
            } catch {
              complete = false;
              errors.push(
                company +
                  " · Incomplete board after " +
                  offset +
                  " postings. Refresh to retry.",
              );
              break;
            }
          }
        }
        const ids = new Set<string>(
          jobs
            .filter((a: Data) => a?.isListed !== false && a?.id)
            .map((a: Data) => String(a.id)),
        );
        complete = complete && jobs.every((a: Data) => !!a?.id);
        if (source === "SmartRecruiters")
          complete =
            complete && !data.offset && ids.size === Number(data.totalFound);
        if (source === "Greenhouse" && data.meta?.total != null)
          complete = complete && jobs.length === Number(data.meta.total);
        counts.set(company, 0);
        let skipped = 0;
        const deadline = Date.now() + 35000;
        for (const a of jobs) {
          try {
            const title = a.title || a.name || a.text;
            if (
              !title ||
              !a.id ||
              a.isListed === false ||
              !categories({ title } as Job).length
            )
              continue;
            const requisition = String(a.id);
            let details: Data;
            if (source === "SmartRecruiters") {
              const prior = known.get(requisition);
              if (prior) {
                counts.set(company, counts.get(company)! + 1);
                continue;
              }
              if (!/^\d+$/.test(requisition) || Date.now() > deadline)
                throw Error();
              const ad = await read(
                smart + slug + "/postings/" + requisition,
                7000,
              );
              const sections = ad.jobAd.sections;
              const description = plain(
                ["jobDescription", "qualifications", "additionalInformation"]
                  .map((k) => sections[k]?.text)
                  .join("\n"),
              );
              if (
                !description ||
                String(ad.id) !== requisition ||
                ad.active === false
              )
                throw Error();
              details = {
                location: a.location.fullLocation || a.location.city,
                country: a.location.country,
                mode: a.location.remote
                  ? "Remote"
                  : a.location.hybrid
                    ? "Hybrid"
                    : "",
                employment: a.typeOfEmployment?.label,
                posted: a.releasedDate?.slice(0, 10),
                url: ad.postingUrl?.startsWith(
                  "https://jobs.smartrecruiters.com/",
                )
                  ? ad.postingUrl
                  : "https://jobs.smartrecruiters.com/" +
                    slug +
                    "/" +
                    requisition,
                description,
                required: plain(sections.qualifications?.text || ""),
              };
            } else details = fields(source, a);
            if (!details.url) throw Error();
            postings.push(
              normalize({
                source,
                sector: "Private",
                listingBoard: line,
                company,
                title,
                requisition,
                ...details,
                sourceFields: Object.keys(details).filter((k) => !!details[k]),
              }),
            );
            counts.set(company, counts.get(company)! + 1);
          } catch (e) {
            skipped++;
            if (e instanceof Error && e.message === "429") {
              errors.push(company + " · rate limit reached");
              break;
            }
          }
        }
        inventories.set(line, { ids, complete: complete && !skipped });
        if (skipped)
          errors.push(
            company + " · " + skipped + " incomplete postings skipped",
          );
      } catch {
        errors.push(company + " feed unavailable. Retry later.");
      }
    }),
  );
  return { postings, errors, counts, inventories };
}
