// Infer missing listing details from the title and description for consistent filters and
// editing.
import type { Job, Data } from "./api";
import { categories, experienceEstimate, specialties } from "./discovery";

function specialty(j: Job, text: string) {
  const entries = Object.entries(specialties).reverse();
  for (const part of [j.title, text]) {
    let best = "",
      max = 0;
    for (const [name, pattern] of entries) {
      const hits = part.match(new RegExp(pattern.source, "gi"))?.length || 0;
      if (hits > max) {
        best = name;
        max = hits;
      }
    }
    if (best) return best;
  }
  return (
    categories(j)[0] ||
    (/\binformation technology\b/i.test(text)
      ? "Information Technology"
      : "N/A")
  );
}

function travel(text: string) {
  if (
    /\b(?:no travel(?: is)?(?: required)?|travel(?: is| will be)? not required|travel required\s*[:–-]?\s*(?:no|none)|zero travel)\b/i.test(
      text,
    )
  )
    return "Not required";
  const pct =
    text.match(
      /\btravel(?:ing|ling)?(?:\s+(?:is|required|requirements?|up to|approximately|of|between|for|about|estimated at|as much as))*\s*[:–-]?\s*(?:up to\s+)?(?:\d{1,3}\s*%?\s*(?:-|–|to|and)\s*)?(\d{1,3})\s*(?:%|percent)/i,
    ) ||
    text.match(
      /\b(\d{1,3})\s*(?:%|percent)\s*(?:(?:domestic|international|overnight|business|regional|local|air)\s+)*travel\b/i,
    );
  if (pct && +pct[1] <= 100) return pct[1] + "%";
  if (
    /\b(?:occasional(?:ly)?|periodic(?:ally)?|infrequent|some|limited)\s+travel|travel(?: is| required)?\s*[:–-]?\s*(?:occasionally?|occasional|periodically|as needed)/i.test(
      text,
    )
  )
    return "Occasional travel";
  if (
    /\b(?:frequent|extensive|regular)\s+travel|travel (?:is |will be )?required\b|travel (?:may be|is occasionally) required\b|must (?:be able to )?travel\b/i.test(
      text,
    )
  )
    return "Required (percentage unspecified)";
  return "";
}

function federalAppointment(text: string) {
  const match = text.match(
    /\b(?:(?:appointment type|type of appointment|appointment)\s*[:–-]?\s*(permanent|temporary|seasonal|term|indefinite|internship|multiple appointment types)\b|(permanent|temporary|seasonal|term|indefinite)\s+(?:appointment|position|employment)\b)/i,
  );
  const value = match?.[1] || match?.[2];
  return value ? value[0].toUpperCase() + value.slice(1).toLowerCase() : "N/A";
}

function appointment(text: string) {
  if (/\btemporary\b/i.test(text)) return "Temporary";
  if (/\bseasonal\b/i.test(text)) return "Seasonal";
  if (
    /\bfixed[- ]term\b|\bterm (appointment|position|employment)\b/i.test(text)
  )
    return "Term";
  if (/\bintern(ship)?\b/i.test(text)) return "Internship";
  if (/\bpermanent\b(?! (?:resident|residency))/i.test(text))
    return "Permanent";
  if (
    /\bcontract\b(?! (?:award|requirements|management|negotiation))/i.test(text)
  )
    return "Contract";
  return "N/A";
}

function relocation(text: string) {
  if (
    /\bno relocation\b|relocation[^.;\n]{0,45}\b(?:no|not|unavailable|unauthorized|isn't)\b|(?:not eligible for|without) relocation/i.test(
      text,
    )
  )
    return "Not authorized";
  if (
    /\brelocation[^.;\n]{0,45}\b(?:authorized|available|offered|provided|paid|reimbursed|yes)\b|(?:offer|provide|paid) relocation\b/i.test(
      text,
    )
  )
    return "Authorized";
  return "N/A";
}

function telework(j: Job, text: string) {
  if (
    /\bno (?:telework|remote work)|(?:telework|remote work)[^.;\n]{0,30}\b(?:no|not|unavailable|prohibited)\b|not (?:eligible for )?(?:telework|remote)|on[- ]?site only|100% on[- ]?site/i.test(
      text,
    )
  )
    return "Not eligible";
  if (
    /\btelework[^.;\n]{0,30}\b(?:yes|eligible|allowed|available|permitted)|eligible for telework|work from home|fully remote|hybrid (?:role|work|schedule)/i.test(
      text,
    ) ||
    /^(remote|hybrid)$/i.test(j.mode)
  )
    return "Eligible";
  return "N/A";
}

// Derive display values for old and new jobs without rewriting the source or a user's corrections.
// Combine field-specific rules in one pass. Preserve existing values when filling in the gaps.
export function suggestFields(raw: Job): Job {
  const text = [
    raw.source === "Adzuna" ? raw.title : "",
    raw.description,
    raw.required,
    raw.specialized,
    raw.preferred,
  ].join("\n");
  const originals: Data = {};
  const j: Job = { ...raw, originals };
  function fill(key: string, value: string) {
    if (value !== raw[key]) {
      originals[key] = raw[key] ?? "";
      j[key] = value;
    }
  }
  if (!raw.category) fill("category", specialty(raw, text));
  const reviewed =
    raw.manualFields?.includes("level") ??
    (raw.original && raw.original.level !== raw.level);
  if (!reviewed && (!raw.level || raw.federal)) {
    const estimate = experienceEstimate(raw);
    if (!raw.level || raw.level === "N/A")
      fill("level", estimate.level || "N/A");
    if (
      estimate.gradeBasis &&
      estimate.level === j.level &&
      !raw.sourceFields?.includes("level")
    )
      j.gradeBasis = estimate.gradeBasis;
  }
  const appt = raw.appointment?.trim();
  fill(
    "appointment",
    appt
      ? /^(temporary|permanent|seasonal|term|contract|internship)$/i.test(appt)
        ? appt[0].toUpperCase() + appt.slice(1).toLowerCase()
        : appt
      : raw.source === "USAJOBS"
        ? // A reference to permanent employees or a temporary assignment in
          // qualification text does not establish the appointment category.
          federalAppointment(text)
        : appointment([raw.title, raw.employment, text].join("\n")),
  );
  const rel = raw.relocation?.trim();
  fill(
    "relocation",
    !rel
      ? relocation(text)
      : /^(yes|authorized)\b/i.test(rel)
        ? "Authorized"
        : /^(no|not authorized)\b/i.test(rel)
          ? "Not authorized"
          : rel,
  );
  const tw = raw.telework?.trim();
  fill(
    "telework",
    !tw
      ? telework(raw, text)
      : /^(yes|eligible|available)\b/i.test(tw)
        ? "Eligible"
        : /^(no|not eligible)\b/i.test(tw)
          ? "Not eligible"
          : tw,
  );
  const trip =
    (/^(n\/a|unknown|unlisted)$/i.test(raw.travel) ? "" : raw.travel?.trim()) ||
    travel(text);
  j.assumedTravel = !trip;
  fill("travel", trip || "Not required");
  return j;
}
