// Browser-side matching and drafting. Normalize posting text, compare it with verified
// experience and choose relevant evidence for documents.
import { issueOf } from "./descriptionQuality";
import coverage from "../../server/skill_coverage.json";
import {
  experienceLine,
  scoredRequirement,
  verificationFlags,
  identity,
  requiredRows,
  requirements,
} from "./qualifications";
import { discoverySource, letter } from "./letter";
import catalog from "../../server/skills.json";
import { type Data, type Job } from "./api";
import { encoder, dot } from "./semantic";
import rules from "../../server/competencies.json";
import { pay, nearby, type Atlas } from "./discovery";
const aliases = new Map<string, string>();
Object.entries(catalog).forEach(([name, other]) =>
  [name, ...other].forEach((x) => aliases.set(x.toLowerCase(), name)),
);
const canon = (s: string) => aliases.get(s.toLowerCase()) || s;
const pattern = new RegExp(
  "(?<!\\w)(?:" +
    Array.from(aliases.keys())
      .sort((a, b) => b.length - a.length)
      .map((x) => x.replace(/[.*+?^$()|[\]\\]/g, "\\$&"))
      .join("|") +
    ")(?!\\w)",
  "gi",
);
const unique = (items: string[]) => Array.from(new Set(items.filter(Boolean)));
export const detect = (s: string) =>
  unique((s.match(pattern) || []).map(canon));
export const items = (s = "") =>
  unique(s.split(/[,;\n•|]/).map((x) => canon(x.trim())));
const lines = (s: string) =>
  s
    .split(/\n/)
    .map((x) => x.trim().replace(/^[-•*]\s*/, ""))
    .filter(Boolean);
const tokens = (s: string) =>
  new Set(
    s
      .toLowerCase()
      .match(/[\w#+]{3,}/g)
      ?.filter(
        (w) =>
          !"and the for with using have required requirements preferred minimum experience must knowledge skills ability"
            .split(" ")
            .includes(w),
      ),
  );
const overlap = (s: string, t: string) => {
  const a = tokens(s),
    b = tokens(t);
  return [...a].filter((w) => b.has(w)).length / Math.max(1, a.size);
};
export function normalize(input: Data) {
  const j: Data = { ...input };
  for (const k of "company title url location description experience education employment mode schedule salary skills preferred required specialized clearance citizenship eligibility grade series requisition deadline posted".split(
    " ",
  ))
    j[k] = (j[k] || "").trim();
  if (!j.company || !j.title) throw Error("Enter a title and employer.");
  if (j.url) {
    let u = new URL(j.url);
    if (!["https:", "http:"].includes(u.protocol) || u.username || u.password)
      throw Error("Choose an HTTP or HTTPS posting URL.");
    if (u.hostname.endsWith("usajobs.gov")) j.source = "USAJOBS";
  }
  const text: string = j.description;
  const prose = requirements(text);
  j.experience ||= prose.filter(experienceLine).join("\n").slice(0, 4000);
  const find = (r: RegExp) => text.match(r)?.[1] || "";
  for (const [k, r] of Object.entries({
    required: /required|must have|minimum qualifications/i,
    preferred: /preferred|nice to have/i,
    specialized: /specialized experience/i,
    education: /degree|bachelor|diploma/i,
    clearance: /clearance/i,
    citizenship: /citizen/i,
    eligibility: /eligib|hiring authority/i,
  })) {
    if (!j[k])
      j[k] = prose
        .filter((x) => r.test(x) && (k !== "required" || !/preferred/i.test(x)))
        .join("\n")
        .slice(0, 4000);
  }
  j.skills ||= detect(
    [j.required, j.preferred, j.specialized, text].join("\n"),
  ).join(", ");
  j.requisition ||= find(
    /(?:announcement number|requisition|job id)\s*[:#-]?\s*([\w-]+)/i,
  );
  j.deadline ||= find(/(?:deadline|closes?)\s*:?\s*([\d/-]+)/i);
  const us = j.deadline.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (us)
    j.deadline =
      us[3] + "-" + us[1].padStart(2, "0") + "-" + us[2].padStart(2, "0");
  j.salary ||= find(
    /(\$\s?[\d,]+(?:\.\d+)?k?(?:\s*(?:-|–|to)\s*\$?[\d,]+(?:\.\d+)?k?)?)/i,
  );
  j.grade ||= find(
    /\b(GS[- ]?\d{1,2}(?:\s*(?:-|–|to|\/)\s*(?:GS[- ]?)?\d{1,2})?)\b/i,
  );
  j.series ||= find(/(?:series\s*[:#-]? ?|GS-)(\d{4})\b/i);
  // Match the desktop's federal schedule rule during a browser recheck.
  j.employment ||=
    j.source === "USAJOBS"
      ? j.schedule ||
        find(
          /\b(?:work schedule|schedule|this (?:position|job) is(?: a)?)\s*[:–-]?\s*(full[- ]time|part[- ]time|shift work|intermittent|job sharing|multiple schedules)\b/i,
        )
      : find(/\b(full[- ]time|part[- ]time|internship|contract)\b/i);
  j.schedule ||= j.employment;
  j.mode ||= find(/\b(hybrid|on-?site|remote)\b/i);
  if (j.source !== "USAJOBS")
    j.appointment ||= find(
      /\b(permanent(?! (?:resident|residency))|temporary|seasonal|term(?=\s+(?:appointment|position|employment)))\b/i,
    );
  j.travel ||= find(
    /travel(?: required)?\s*[:\-]?\s*(?:up to )?(?:\d{1,3}\s*%?\s*(?:-|–|to)\s*)?(\d+\s*%|none|not required|occasional travel)/i,
  );
  j.relocation ||= find(
    /relocation(?: expenses)?\s*[:\-]?\s*(authorized|not authorized|yes|no)/i,
  );
  j.telework ||= find(
    /telework(?: eligible)?\s*[:\-]?\s*(yes|no|eligible|not eligible|n\/a)/i,
  );
  j.federal = j.sector
    ? j.sector === "Federal"
    : !!(j.grade || j.series || j.source === "USAJOBS");
  return j;
}
// Assemble the match score and explanation together so the same evidence appears in the job
// details.
const system = new RegExp(rules.systems, "i");
const components = Object.entries(rules.rules).map(([name, rule]) => ({
  name,
  need: new RegExp(rule.need, "i"),
  proof: new RegExp(rule.proof, "i"),
  technical: "system" in rule && rule.system,
}));
const negative =
  /\b(no|never|without|lack(?:s|ing)?|not|interested in|learning|studying|planning to|seeking|aspiring|want to)\b/i;
function competencies(line: string, proof = false) {
  if (proof && negative.test(line)) return [];
  return components
    .filter(
      (c) =>
        (proof ? c.proof : c.need).test(line) &&
        (!c.technical || system.test(line)),
    )
    .map((c) => c.name);
}
// Use only verified skill names and work statements. Keep supporting
// excerpts for review without changing any saved profile fields.
export function report(j: Job, p: Data, s: Data, map: Atlas) {
  if (!p) return null;
  const proof = [
    "summary",
    "skills",
    "education",
    "experience",
    "projects",
    "federal",
    "certifications",
  ]
    .map((k) => p[k])
    .join("\n")
    .toLowerCase();
  const keys = matchingSkills(p.skills);
  const quotes = new Map<string, string>();
  for (const line of lines(
    [
      ...items(p.skills),
      p.experience,
      p.projects,
      p.federal,
      p.achievements,
    ].join("\n"),
  )) {
    if (negative.test(line)) continue;
    for (const name of [...detect(line), ...competencies(line, true)]) {
      if (!keys.has(name.toLowerCase()))
        quotes.set(name.toLowerCase(), line.slice(0, 400));
      keys.add(name.toLowerCase());
    }
  }
  const central = [];
  if (
    /\b(?:developers?|engineers?|programmers?|architects?|administrators?|specialists?|analysts?|consultants?|admins?)\b/i.test(
      j.title,
    ) &&
    !/(?:\bor\b|preferred|optional)/i.test(j.title)
  )
    central.push(...detect(j.title));
  for (const row of lines([j.required, j.specialized].join("\n"))) {
    if (
      /\b(?:must|required|mandatory|minimum)\b/i.test(row) &&
      !/\b(?:or|preferred|optional|desirable|plus|learning|not|without)\b/i.test(
        row,
      )
    )
      central.push(...detect(row));
  }
  const specialties = unique(
    central.filter((x) => rules.specialties.includes(x)),
  );
  const criticalGaps = specialties.filter((x) => !keys.has(x.toLowerCase()));
  const required = unique([...items(j.skills), ...specialties]),
    transferable = required.filter((x) => keys.has(x.toLowerCase()));
  const supported = new Set(transferable);
  // Treat a full competency phrase like the same wording in a requirement.
  // Partial support can earn points but stays visible as missing evidence.
  const values = required.map((name) => {
    if (transferable.includes(name)) return 1;
    const parts = competencies(name);
    if (!parts.length || detect(name).some((x) => !keys.has(x.toLowerCase())))
      return 0;
    const hits = parts.filter((x) => keys.has(x.toLowerCase()));
    hits.forEach((x) => supported.add(x));
    if (hits.length === parts.length) transferable.push(name);
    return (0.85 * hits.length) / parts.length;
  });
  const skillGaps = required.filter((x) => !transferable.includes(x));
  const scores: Record<string, number> = {},
    missing: string[] = [],
    flags: string[] = [];
  if (required.length)
    scores.Skills = Math.round(
      (100 * values.reduce((a, b) => a + b, 0)) / required.length,
    );
  const clauses = requiredRows(j);
  const seen = new Set<string>();
  for (const label of ["Required", "Preferred", "Education", "Experience"]) {
    const req = (
      label === "Required" ? clauses : requirements(j[label.toLowerCase()])
    ).filter(scoredRequirement);
    if (label === "Experience" && !req.length)
      req.push(...clauses.filter(experienceLine));
    if (!req.length) continue;
    scores[label] = Math.round(
      req.reduce((sum, x) => {
        const comparison = identity(x);
        let value = proof.includes(comparison) ? 1 : overlap(comparison, proof);
        const parts = competencies(x);
        if (parts.length) {
          const proven = parts.filter((n) => keys.has(n.toLowerCase()));
          proven.forEach((n) => supported.add(n));
          const tools = detect(x);
          const ratio = Math.min(
            proven.length / parts.length,
            tools.length
              ? tools.filter((t) => keys.has(t.toLowerCase())).length /
                  tools.length
              : 1,
          );
          value = Math.max(value, 0.85 * ratio);
          if (
            parts.length > 1 &&
            proven.length < parts.length &&
            !proof.includes(comparison)
          )
            value = Math.min(value, Math.max(0.35, ratio));
        }
        if (value < 0.65 && !seen.has(comparison)) {
          missing.push(label + " · " + x);
          seen.add(comparison);
        }
        return sum + value * 100;
      }, 0) / req.length,
    );
  }
  missing.push(
    ...skillGaps
      .filter((x) => !seen.has(identity(x)))
      .map((x) => "Skills · " + x),
  );
  if (pay(j).length) scores.Salary = pay(j)[1] >= s.minimum ? 100 : 0;
  if (j.federal)
    flags.push(
      "Review the announcement, specialized experience and hiring eligibility.",
    );
  flags.push(...verificationFlags(j));
  const weight = Object.keys(scores).reduce((v, k) => v + s.weights[k], 0);
  const rawScore = weight
    ? Math.round(
        Object.keys(scores).reduce((v, k) => v + scores[k] * s.weights[k], 0) /
          weight,
      )
    : null;
  const computed =
    rawScore !== null && criticalGaps.length
      ? Math.min(rawScore, 25)
      : rawScore;
  // Retain the old number for the website audit only. Pay and location
  // alone do not indicate the candidate meets the job requirements.
  const descriptionIssue = issueOf(j);
  const substantive = Object.keys(scores).some(
    (k) => !["Location", "Salary"].includes(k) && s.weights[k],
  );
  const score = descriptionIssue || !substantive ? null : computed;
  return {
    proseVersion: 5,
    descriptionIssue,
    rawScore: computed,
    provisionalScore: descriptionIssue && substantive ? computed : null,
    criticalGaps,
    nearby: nearby(map, j, s),
    evidenceLinks: [...supported]
      .filter((n) => quotes.has(n.toLowerCase()))
      .map((skill) => ({
        skill,
        section: "Verified profile",
        text: quotes.get(skill.toLowerCase()),
      })),
    score,
    scores,
    missing,
    flags,
    transferable,
    skillGaps,
    recommendation: criticalGaps.length
      ? "Skip"
      : score != null &&
          score >= s.threshold &&
          !flags.length &&
          scores.Skills > 0
        ? "Apply"
        : "Review",
    explanation:
      descriptionIssue ||
      (!substantive
        ? "Pay and location alone cannot establish a qualification match."
        : "Weighted overlap of verified skills, qualifications and stated pay. Unlisted criteria are excluded. This estimate is independent of employer screening."),
  };
}
// Connect federal requirements with candidate evidence for line-by-line review.
export function matrix(j: Job, p?: Data) {
  const history = lines([p?.experience, p?.federal].join("\n"));
  const proof = new Map<string, string>();
  for (const line of history)
    for (const name of competencies(line, true))
      if (!proof.has(name)) proof.set(name, line);
  return requiredRows(j)
    .filter(scoredRequirement)
    .map((requirement) => {
      const need = identity(requirement);
      let best =
          history.sort((a, b) => overlap(need, b) - overlap(need, a))[0] || "",
        score = overlap(need, best);
      const parts = competencies(requirement);
      const hits = parts.filter((name) => proof.has(name));
      if (
        hits.length &&
        detect(requirement).every((x) =>
          detect(hits.map((n) => proof.get(n)).join(" ")).includes(x),
        ) &&
        (0.85 * hits.length) / parts.length > score
      ) {
        best = unique(hits.map((name) => proof.get(name)!)).join("\n");
        score = (0.85 * hits.length) / parts.length;
      }
      return {
        requirement,
        strength:
          score >= 0.75 ? "Strong overlap" : score ? "Partial" : "Missing",
        recommendation: score
          ? best
          : "Add supporting facts to your master resume.",
        missing: "Verify scope, dates, hours and grade equivalence.",
      };
    });
}
// Use the selected job to prioritize profile content for the requested document.
export async function compose(j: Job, p: Data, opt: Data) {
  const encode = await encoder();
  const goals = [
    j.required,
    j.specialized,
    j.skills,
    j.preferred,
    j.description,
  ].map((x, i) => ({
    v: encode(x || ""),
    weight: [1, 0.98, 0.95, 0.55, 0.65][i],
  }));
  const query = [
    j.title,
    j.required,
    j.specialized,
    j.skills,
    j.description,
  ].join(" ");
  const cache = new Map<string, number>();
  function score(s: string) {
    if (!cache.has(s)) {
      const v = encode(s);
      cache.set(
        s,
        overlap(s, query) +
          Math.max(0, ...goals.map((g) => g.weight * dot(g.v, v))),
      );
    }
    return cache.get(s)!;
  }
  const order = (a: string, b: string) => score(b) - score(a);
  const facts = lines(
    [p.experience, p.projects, p.summary, j.federal ? p.federal : ""].join(
      "\n",
    ),
  ).sort(order);
  const focus: string[] = [...j.report!.transferable].sort(order).slice(0, 5);
  const skills = unique([...focus, ...items(p.skills).sort(order)]);
  const master = opt.template === "Master" && opt.kind !== "Cover letter";
  const summary = (p.summary || "").split("\n");
  const relocate =
    master && /^(willing|open) to relocate/i.test(summary[0])
      ? summary.shift()
      : "";
  const contact = master
    ? [
        p.name,
        [p.location, p.phone, p.email, p.links, relocate]
          .filter(Boolean)
          .join("  |  "),
      ]
        .filter(Boolean)
        .join("\n")
    : [
        p.name,
        [p.email, p.phone, p.location].filter(Boolean).join("  |  "),
        p.links,
      ]
        .filter(Boolean)
        .join("\n");
  const heading = [j.title, j.series, j.grade, j.requisition]
    .filter(Boolean)
    .join(" · ");
  const target = j.title + " at " + j.company;
  const fed =
    opt.kind === "Federal resume" ||
    (opt.kind === "Cover letter" && opt.tone === "Formal federal");
  const paragraphs = [contact];
  if (opt.kind === "Cover letter") {
    const draft = letter(p, j, opt.tone, heading, focus, facts);
    paragraphs.push(...draft.paragraphs);
    facts.splice(0, facts.length, ...draft.evidence);
  } else {
    function section(k: string, v: string) {
      if (v?.trim()) paragraphs.push(k.toUpperCase() + "\n" + v.trim());
    }
    if (fed) section("Target announcement", heading);
    else if (!master) section("Target position", target);
    section(
      fed ? "Qualifications summary" : "Professional summary",
      (focus.length && opt.mode !== "Conservative"
        ? "Relevant background in " +
          focus.slice(0, opt.mode === "Aggressive" ? 5 : 3).join(", ") +
          ".\n"
        : "") + summary.join(master ? " " : "\n"),
    );
    section("Technical skills", skills.join(", "));
    const work = (p.experience || "").replace(
      /(?:^[ \t]*[-•*]\s+[^\n]*(?:\n|$))+/gm,
      (group: string) =>
        opt.mode === "Conservative"
          ? group
          : group.trimEnd().split("\n").sort(order).join("\n") +
            (group.endsWith("\n") ? "\n" : ""),
    );
    section(fed ? "Relevant employment" : "Experience", work);
    if (fed) {
      section("Federal employment details", p.federal);
      section("Hiring eligibility", p.eligibility);
      section("Clearance", p.clearance);
    }
    const projects = (p.projects || "")
      .replace(/^skills used[ \t]+:/gim, "Skills Used:")
      .split(/\n\s*\n|(?<=^skills used:[^\n]*\.)\n/im)
      .filter(Boolean)
      .sort(order)
      .map((block: string) => {
        const rows = block.split("\n");
        if (
          !master ||
          rows.length < 3 ||
          !/^skills used:/i.test(rows.at(-1)!) ||
          /^[-•*]\s/m.test(block)
        )
          return block;
        return [
          rows[0],
          rows
            .slice(1, -1)
            .join("\n")
            .replace(/(\w)-\n(?=[a-z])/g, "$1-")
            .replaceAll("\n", " "),
          rows.at(-1),
        ].join("\n");
      });
    section("Projects", projects.join("\n\n"));
    section("Education", p.education);
    section("Certifications", p.certifications);
  }
  const checks: string[] = [];
  if (fed && opt.kind === "Cover letter")
    checks.push(
      "Confirm the announcement number and agency instructions before sending.",
    );
  if (opt.kind === "Cover letter" && !discoverySource(j))
    checks.push("Add where you found this opening before sending.");
  if (opt.kind === "Cover letter" && !facts.length)
    checks.push(
      "Add a verified example of relevant work before sending this letter.",
    );
  if (opt.kind === "Federal resume") {
    if (!p.email || !p.phone)
      checks.push("Verify your email and phone number.");
    if (!/\d+\s*(?:hrs|hours)/i.test(p.experience + " " + p.federal))
      checks.push("Include hours per week for each role.");
    if (
      !/\d{1,2}\/\d{4}|[a-z]{3,9}\s+\d{4}/i.test(p.experience + " " + p.federal)
    )
      checks.push("Include employment dates with months and years.");
  }
  return {
    ...opt,
    focus,
    checks,
    text: paragraphs.join("\n\n"),
    profileId: p.id,
    method:
      opt.kind === "Cover letter"
        ? "Local template · Model2Vec evidence ranking"
        : "On-device AI · Model2Vec",
    evidence: facts.slice(0, 6),
    unsupported: j.report!.skillGaps,
    approved: false,
    updated: new Date().toISOString(),
  };
}

export function matchingSkills(skills = "") {
  const keys = new Set(items(skills).map((x) => x.toLowerCase()));
  for (const [specific, general] of Object.entries(coverage))
    if (keys.has(specific)) keys.add(general.toLowerCase());
  return keys;
}
