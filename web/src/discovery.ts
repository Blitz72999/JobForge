// Turn search controls into tests on stored job fields. These helpers run locally when filters
// change, without consuming provider credits.
import { oldPostingAge } from "./PostingAge";
import { stateOptions } from "./usLocation";
import series from "../../server/series.json";
import travelCodes from "../../server/travel.json";
import { day, rank, type Job } from "./api";
export const specialties: Record<string, RegExp> = {
  Cybersecurity:
    /\b(cyber\w*|infosec|information security|security (?:analyst|specialist|consultant)|vulnerability|GRC|IAM|IT security|RMF|security compliance)\b/i,
  "IT Operations":
    /\b(IT ops|IT operations|operations analyst|infrastructure|cloud|devops|platform engineer|site reliability|SRE|IT automation|data center|IT management)\b/i,
  "IT Service Desk & End User Support":
    /help ?desk|service ?desk|desktop|end.user|support (engineer|technician|specialist|analyst)|tech(nical)? support|customer support|user support|IT support|field support/i,
  "Network Engineering & Administration":
    /\b(network\w*|NOC|telecom\w*|networks?|routing|switching|wireless|LAN|WAN)\b/i,
  "Offensive Security & Testing":
    /penetration test|pen ?test|offensive security|security test|red team|ethical hack|vulnerability (?:test|assessment)/i,
  "Security Engineering & Architecture":
    /security (?:engineer|architect)|secure architecture|devsecops|cloud security|identity (?:and access|engineer)|application security/i,
  "Security Operations & Incident Response":
    /\bSOC\b|security operations|incident response|threat|digital forensic|blue team|security monitoring/i,
  "System Administration":
    /systems? (?:admin|engineer)|sysadmin|IT admin|windows admin|linux admin|server admin|endpoint admin|systems management/i,
};
export const levels = [
  "Entry level / new grad",
  "Junior",
  "Mid-level",
  "Senior",
  "Expert",
];
export const ranges = ["0–2", "2–4", "4–6", "6–8", "8+"];
export const grades = Array.from({ length: 15 }, (_, i) => "GS-" + (i + 1));
export function categories(j: Job) {
  const title = j.title,
    explicit = j.category && j.category !== "N/A" ? [j.category] : [];
  const found = Object.entries(specialties)
    .filter(([, re]) => re.test(title))
    .map(([name]) => name);
  const general =
    /\b(IT|information technology|information systems|software|computer (science|scientist|specialist)|security|systems analyst|database|programmer)\b/i.test(
      title,
    ) && !/physical security|security guard|security officer/i.test(title);
  const it =
    found.length ||
    general ||
    /^(2210|1550|0335|0854|0391)$/.test(j.series) ||
    explicit.length;
  if (!it) return [];
  if (!found.length && general)
    for (const [name, re] of Object.entries(specialties))
      if (re.test(j.required + " " + j.specialized)) found.push(name);
  if (found.some((n) => n.includes("Security") || n.includes("Incident")))
    found.push("Cybersecurity");
  return Array.from(new Set(["Information Technology", ...explicit, ...found]));
}
const gradeIndex = (low: number) =>
  low <= 7 ? 0 : low <= 9 ? 1 : low <= 11 ? 2 : low <= 13 ? 3 : 4;

// Interpret experience clues when the listing lacks a structured level.
export function experienceEstimate(j: Job) {
  const text = [
    j.experience,
    j.required,
    j.description,
    j.specialized,
    j.source === "Adzuna" ? j.title : "",
  ].join("\n");
  const federal =
    j.federal ??
    (j.sector
      ? j.sector === "Federal"
      : !!(j.grade || j.series || j.source === "USAJOBS"));
  const signals = [
    /entry.level|new grad|\bintern(ship)?\b/i,
    /junior|\bjr\b/i,
    /mid[- ]level/i,
    /senior|\bsr\b/i,
    /expert|principal|staff engineer|architect/i,
  ];
  const titleLevel = signals.findIndex((r) => r.test(j.title));
  if (titleLevel >= 0) return { level: levels[titleLevel] };
  if (/\bno (?:prior )?experience (?:is )?(?:needed|required)\b/i.test(text))
    return { level: levels[0] };
  const label = text.match(
    /\b(?:entry[- ]level|new graduate|junior|mid[- ]level|senior|expert)(?= (?:role|position|level|candidate|engineer|analyst|specialist))\b/i,
  )?.[0];
  if (federal && label)
    return { level: levels[signals.findIndex((r) => r.test(label))] };
  // A year of equivalent lower-grade service is a qualification, not total
  // career experience. Never turn that duration into an entry-level label.
  const numbers = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
  ];
  for (const match of text.matchAll(
    /\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)(?:\s*\(\d+\))?(?:\s*(?:[-–]|to)\s*\d+)?\+?[ -]*(?:years?|yrs?)\b(?=[^.;\n]{0,50}\b(?:experience|exp|working|in|of relevant|required)\b)/gi,
  )) {
    const years = Number.isNaN(+match[1])
      ? numbers.indexOf(match[1].toLowerCase())
      : +match[1];
    const context =
      text
        .slice(Math.max(0, match.index! - 32), match.index!)
        .split(/[.;\n]/)
        .at(-1) +
      text.slice(match.index!, match.index! + 155).split(/[.;\n]/)[0];
    if (
      federal &&
      (years === 1 ||
        /speciali[sz]ed experience|equivalent to|lower grade|time.in.grade/i.test(
          context,
        ))
    )
      continue;
    return { level: levels[Math.min(4, Math.floor(years / 2))] };
  }
  if (federal) {
    // For pre-upgrade USAJOBS imports, the grade came from a structured
    // feed field even though the old record has no sourceFields metadata.
    const posted =
      j.sourceFields?.includes("grade") ||
      j.manualFields?.includes("grade") ||
      (!j.sourceFields && j.source === "USAJOBS");
    // GG and IC use numbered grades. NH broadband levels span several
    // grades, so use the lower end for a conservative estimate. Never use
    // these estimates for GS filtering or to determine eligibility.
    const band =
      posted && j.grade?.trim().match(/^(GG|IC|NH)[ -]?(\d{1,2})\b/i);
    if (band) {
      const plan = band[1].toUpperCase();
      const number = +band[2];
      const low = plan === "NH" ? [0, 1, 5, 12, 14][number] : number;
      if (low >= 1 && low <= 15)
        return {
          level: levels[gradeIndex(low)],
          gradeBasis: plan + "-" + number,
        };
    }
    const titleGrade = j.title.match(/\bGS[- ]?(?:\d{4}-)?(\d{1,2})\b/i);
    const candidates =
      !posted && titleGrade
        ? [+titleGrade[1]].filter((x) => x >= 1 && x <= 15)
        : gs(j.grade);
    const qualifying =
      !posted &&
      !titleGrade &&
      candidates.length === 1 &&
      [
        ...(j.description || "").matchAll(
          /\b(?:equivalent (?:to|in)|next lower|at least at|at the)\s+(?:the )?(?:grade )?GS[- ]?(\d{1,2})\b/gi,
        ),
      ].some((m) => +m[1] === candidates[0]);
    if (candidates.length && !qualifying) {
      const low = Math.min(...candidates);
      const index = gradeIndex(low);
      return { level: levels[index], gradeBasis: "GS-" + low };
    }
  }
  return {
    level: label ? levels[signals.findIndex((r) => r.test(label))] || "" : "",
  };
}

export function experience(j: Job) {
  return j.level || experienceEstimate(j).level;
}
export function pay(j: Job) {
  // The desktop supplies the same normalized range used by its scorer.
  if ("annualPay" in j)
    return j.annualPay ? [j.annualPay.low, j.annualPay.high] : [];
  if (/hour|per hr|\/hr|weekly|monthly/i.test(j.salary)) return [];
  const amounts = (
    j.salary
      ?.toLowerCase()
      .replaceAll(",", "")
      .match(/\d+(?:\.\d+)?k?/g) ?? []
  )
    .map((x) => parseFloat(x) * (x.endsWith("k") ? 1000 : 1))
    .filter((x) => x >= 1000);
  return amounts.length ? [Math.min(...amounts), Math.max(...amounts)] : [];
}
export function gs(grade: string) {
  if (!grade || !/\bgs\b|\bgs\d|^\d/i.test(grade)) return [];
  const nums = (grade.match(/\d+/g) || [])
    .map(Number)
    .filter((n) => n > 0 && n <= 15);
  if (nums.length === 2 && /\d\s*(?:-|–|to)\s*(?:GS-?)?\d/i.test(grade))
    return grades
      .map((_, i) => i + 1)
      .filter((i) => i >= nums[0] && i <= nums[1]);
  return nums;
}
const tidy = (s: string = "") => s.toLowerCase().replace(/[^a-z0-9]/g, "");
export type Point = [number, number];
export type Atlas = Map<string, Point | null>;
// Prepare location lookups once so a mileage filter can compare many jobs to the same search
// origin.
export function indexPlaces(rows: [string, string, string, number, number][]) {
  const map: Atlas = new Map(),
    states = new Map<string, string>();
  for (const [zip, city, state, lat, lng] of rows) {
    const point: Point = [lat, lng],
      key = tidy(city),
      full = key + state.toLowerCase();
    map.set(zip, point);
    if (!map.has(full)) map.set(full, point);
    if (!map.has(key)) {
      states.set(key, state);
      map.set(key, point);
    }
    if (states.get(key) !== state) map.set(key, null);
  }
  map.set("nyc", map.get("newyorkny") || null);
  map.set("newyorkcity", map.get("newyorkny") || null);
  return map;
}
// Search and local scoring share one cached coordinate index. No address
// or location query is sent outside the installed app.
let pending: Promise<Atlas> | undefined;
export function locationIndex() {
  return (pending ??= fetch("/locations.json")
    .then((r) => r.json())
    .then(indexPlaces)
    .catch((e) => {
      pending = undefined;
      throw e;
    }));
}
const codes = new Map(
  Object.entries(stateOptions).map(([code, name]) => [
    name.toLowerCase(),
    code,
  ]),
);
function locality(place: string) {
  const parts = place
    .replace(/\b(?:hybrid|on[- ]?site|remote)\b|[()]/gi, "")
    .trim()
    .replace(/,?\s*\b(?:United States(?: of America)?|USA|US)$/i, "")
    .replace(/^[ ,\-]+|[ ,\-]+$/g, "")
    .split(",")
    .map((x) => x.trim());
  if (parts.length > 1)
    parts[parts.length - 1] =
      codes.get(parts.at(-1)!.toLowerCase()) || parts.at(-1)!;
  return parts.join(", ");
}
export function nearby(map: Atlas, j: Job, s: Record<string, any>) {
  if (j.mode?.toLowerCase() === "remote")
    return (
      !!s.remote &&
      !/\b(?:non[- ]remote|not (?:a )?remote|no remote (?:work|option|positions?)|remote (?:work )?(?:is )?(?:not allowed|not available|not permitted|not authorized)|remote job\s*:?\s*no)\b/i.test(
        [j.title, j.location, j.description?.slice(0, 1200)].join(" "),
      )
    );
  const base = locality(s.base || "");
  const origin = base && locate(map, base);
  const extras = new Set(
    (s.extras || "")
      .split(/[,;\n•]/)
      .map(tidy)
      .filter((x: string) => x.length > 2),
  );
  return (j.location || "").split(/[;|•\n]/).some((part) => {
    const city = locality(part);
    if (!city) return false;
    if (
      (base && tidy(base) === tidy(city)) ||
      extras.has(tidy(city)) ||
      extras.has(tidy(city.split(",")[0]))
    )
      return true;
    if (
      !base &&
      s.homeState &&
      [s.homeState, stateOptions[s.homeState]?.toUpperCase()].includes(
        city.split(", ").at(-1)!.toUpperCase(),
      )
    )
      return true;
    const dest = locate(map, city);
    return !!(origin && dest && miles(origin, dest) <= s.radius);
  });
}
export function locate(map: Atlas, place: string) {
  const zip = place.match(/\b\d{5}\b/)?.[0];
  const clean = locality(place);
  return map.get(zip || tidy(clean));
}
export function miles(a: Point, b: Point) {
  const rad = Math.PI / 180;
  return (
    7918 *
    Math.asin(
      Math.min(
        1,
        Math.hypot(
          Math.sin(((a[0] - b[0]) * rad) / 2),
          Math.sqrt(Math.cos(a[0] * rad) * Math.cos(b[0] * rad)) *
            Math.sin(((a[1] - b[1]) * rad) / 2),
        ),
      ),
    )
  );
}
export const defaults = {
  q: "",
  specialty: "",
  min: "",
  max: "",
  grade: "",
  series: "",
  schedule: "",
  appointment: "",
  travelCodes: [] as string[],
  relocation: "",
  telework: "",
  type: "",
  location: "",
  distance: "",
  level: "",
  sort: "Newest",
  saved: "",
  hideOld: "",
  remote: "",
};
export type Filters = typeof defaults;
export const occupations: Record<string, string> = series;
export const travelOptions: Record<string, string> = travelCodes;
// Normalize travel wording before comparing it with the selected travel category.
export function travelCode(j: Job) {
  const value = String(j.travel ?? "").trim();
  if (Object.hasOwn(travelOptions, value)) return value;
  if (/not required|none|no travel|^no$/i.test(value)) return "0";
  if (/occasional/i.test(value)) return "1";
  const num =
    value.match(/(?:-|–|\bto)\s*(\d{1,3})\s*(?:%|percent|$)/i) ||
    value.match(/\b(\d{1,3})\s*(?:%|percent|$)/i);
  if (!num || +num[1] > 100) return "";
  const n = +num[1];
  return n === 0 ? "0" : n <= 25 ? "2" : n <= 50 ? "5" : n <= 75 ? "7" : "8";
}
// Apply shared and sector-specific criteria together. A missing optional filter leaves that
// dimension unrestricted.
export function searchJobs(
  jobs: Job[],
  fed: boolean,
  f: Filters,
  map: Atlas,
  travelCounts?: Record<string, number>,
): Job[] {
  const here = locate(map, f.location);
  const dist = (j: Job) => {
    const there = locate(map, j.location || "");
    return here && there ? miles(here, there) : Infinity;
  };
  const matches = jobs.filter((j) => {
    if (
      !!j.federal !== fed ||
      (f.hideOld && oldPostingAge(j.posted)) ||
      (f.saved && !j.saved && j.status !== "Shortlisted")
    )
      return false;
    const cats = categories(j);
    if (f.specialty && !cats.includes(f.specialty)) return false;
    if (
      f.q &&
      ![
        j.title,
        j.company,
        j.description,
        j.skills,
        j.required,
        j.series,
        j.requisition,
        j.source,
      ]
        .join(" ")
        .toLowerCase()
        .includes(f.q.toLowerCase().trim())
    )
      return false;
    const [low, high] = pay(j);
    if (
      (f.min && (!high || high < +f.min)) ||
      (f.max && (!low || low > +f.max)) ||
      (f.min && f.max && +f.min > +f.max)
    )
      return false;
    if (
      f.location &&
      !f.distance &&
      !tidy(j.location).includes(tidy(f.location)) &&
      (!here || dist(j) > 0)
    )
      return false;
    if (f.distance && (!here || dist(j) > +f.distance)) return false;
    if (f.remote && tidy(j.mode) !== tidy(f.remote)) return false;
    if (f.level && experience(j) !== f.level) return false;
    if (fed) {
      if (f.grade && !gs(j.grade).includes(+f.grade.slice(3))) return false;
      if (
        f.series === "all"
          ? !Object.hasOwn(occupations, j.series)
          : f.series && !String(j.series).includes(f.series.trim())
      )
        return false;
      if (
        f.schedule &&
        !tidy(j.schedule || j.employment || "N/A").includes(tidy(f.schedule))
      )
        return false;
      if (
        f.appointment &&
        !tidy(j.appointment || "N/A").includes(tidy(f.appointment))
      )
        return false;
      const relocation = /^yes|^authorized/i.test(j.relocation)
        ? "Authorized"
        : /^no|not authorized/i.test(j.relocation)
          ? "Not authorized"
          : "N/A";
      if (f.relocation && relocation !== f.relocation) return false;
      const telework = /^yes|^eligible|^available/i.test(j.telework)
        ? "Eligible"
        : /^no|not eligible/i.test(j.telework)
          ? "Not eligible"
          : "N/A";
      if (f.telework && f.telework !== telework) return false;
      const code = travelCode(j);
      if (travelCounts && j.assumedTravel)
        travelCounts.assumed = (travelCounts.assumed || 0) + 1;
      if (travelCounts) travelCounts[code] = (travelCounts[code] || 0) + 1;
      if (f.travelCodes.length && !f.travelCodes.includes(code)) return false;
    } else {
      if (
        f.type &&
        !tidy(
          [j.employment, j.schedule, j.appointment, j.title].join(" "),
        ).includes(tidy(f.type === "Internship" ? "intern" : f.type))
      )
        return false;
    }
    return true;
  });
  const comparators: Record<string, (a: Job, b: Job) => number> = {
    "Highest pay": (a, b) => (pay(b)[1] || 0) - (pay(a)[1] || 0),
    Newest: (a, b) => (b.posted || b.stamp).localeCompare(a.posted || a.stamp),
    Location: (a, b) => a.location.localeCompare(b.location),
    Distance: (a, b) => dist(a) - dist(b),
    "Job type": (a, b) => a.employment.localeCompare(b.employment),
    "Closing soon": (a, b) =>
      (a.deadline || "9999").localeCompare(b.deadline || "9999"),
    "Best match": rank,
  };
  return matches
    .sort((a, b) => comparators[f.sort]?.(a, b) || b.id - a.id)
    .map((j) => ({
      ...j,
      distance: Number.isFinite(dist(j)) ? Math.round(dist(j)) : null,
    }));
}
export function eligible(j: Job) {
  return (
    j.federal &&
    j.status === "Discovered" &&
    !j.applied &&
    !j.expiry?.label.startsWith("Expired") &&
    (!j.deadline || j.deadline.slice(0, 10) >= day(new Date())) &&
    j.report?.score != null
  );
}
