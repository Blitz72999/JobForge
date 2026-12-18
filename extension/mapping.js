// Match repeated work and education fields by row and date component. A missing row should
// yield no suggestion.
function historyValue(f, fields) {
  const row = fields[f.history]?.[f.row];
  if (!row) return "";
  const k = f.full;
  if (/currently|present|still work/.test(k)) return "";
  if (/start|from|end|until|graduat|to date|date to|^to\b/.test(k)) {
    const date = (/start|from/.test(k) ? row.start : row.end) || "";
    if (!date || /present|current/i.test(date)) return "";
    const year = date.match(/\b(?:19|20)\d\d\b/)?.[0];
    const month =
      date.match(/^(\d{1,2})[\/-]/)?.[1] || date.match(/^\d{4}-(\d\d)/)?.[1];
    if (/year/.test(k)) return year || "";
    if (f.type === "month")
      return year && month ? year + "-" + month.padStart(2, "0") : "";
    if (/month/.test(k)) {
      if (!month) return date.match(/^[a-z]+/i)?.[0] || "";
      const long = new Date(2000, +month - 1, 1).toLocaleString("en-US", {
        month: "long",
      });
      return (
        [month.padStart(2, "0"), String(+month), long, long.slice(0, 3)].find(
          (v) => f.options.includes(v),
        ) || month.padStart(2, "0")
      );
    }
    return date;
  }
  const map =
    f.history === "roles"
      ? [
          [/job title|position|title|role name/, row.title],
          [/description|responsibilit|duties|accomplishment/, row.description],
          [/location|city/, row.location],
          [/company|employer|organization/, row.employer],
        ]
      : [
          [/concentration|specialization/, row.concentration],
          [/location|city/, row.location],
          [/field of study|major|discipline/, row.major],
          [/degree|qualification/, row.degree],
          [/school|institution|university|college/, row.school],
        ];
  return map.find(([re]) => re.test(k))?.[1] || "";
}
// Use the field description to choose a profile value for review in the assistant.
function suggest(f, p) {
  if (
    f.sensitive ||
    f.checked ||
    f.type === "file" ||
    (!["radio", "checkbox"].includes(f.type) &&
      !f.type.startsWith("select") &&
      f.value)
  )
    return "";
  const fields = p.fields;
  const norm = (x) => x.toLowerCase().replace(/\*/g, "").trim();
  const exact = p.answers.find(
    (a) => norm(a.question) === norm(f.question),
  )?.answer;
  if (f.value && f.type.startsWith("select") && !exact) return "";
  if (f.type === "checkbox")
    return exact && /^(yes|true)$/i.test(exact) ? exact : "";
  if (f.type === "radio")
    return exact && [f.value, f.label].some((x) => norm(x) === norm(exact))
      ? exact
      : "";
  // Prefer component fields over a single location or links string.
  // A city/state profile does not supply a street address. Only propose
  // unambiguous URL types and let the user verify name components.
  const names = (fields.name || "").trim().split(/\s+/);
  const location = (fields.location || "").trim();
  const parts = location.match(
    /^([^,]+),\s*([a-z]{2})(?:\s+(\d{5}(?:-\d{4})?))?$/i,
  );
  const links = (fields.links || "").split(/[\s,|]+/).filter(Boolean);
  const link = (site) => links.find((v) => site.test(v)) || "";
  const map = [
    [/first ?name|given name/, names[0]],
    [/last ?name|family name|surname/, names.length > 1 ? names.at(-1) : ""],
    [/middle ?name|additional name/, names.slice(1, -1).join(" ")],
    [/full ?name|^name\b/, fields.name],
    [/e ?mail/, fields.email],
    [
      /phone (?:device|type|country|extension)|country (?:phone|code)|address line|street|address [12]/,
      "",
    ],
    [/phone|mobile|\btel\b/, fields.phone],
    [/postal|zip/, parts?.[3]],
    [/\bcity\b|address level2/, parts?.[1]],
    [/\bstate\b|address level1/, parts?.[2]],
    [/address|location/, fields.location],
    [/linkedin|linked in/, link(/^(?:https?:\/\/)?(?:www\.)?linkedin\.com\//i)],
    [/github|git hub/, link(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i)],
    [/website|portfolio/, links.length === 1 ? links[0] : ""],
    [/employment history|work experience/, fields.experience],
    [/education/, fields.education],
    [/certifications/, fields.certifications],
    [/skills/, fields.skills],
    [/salary|compensation/, fields.salary],
    [/availability|start date/, fields.availability],
  ];
  const narrative =
    /\?|^(describe|explain|tell |give |why |how |what |please )/i.test(
      f.question,
    );
  const value =
    exact ||
    (narrative
      ? ""
      : f.history
        ? historyValue(f, fields) ||
          (!fields[f.history]?.length &&
          f.type === "textarea" &&
          /^(work experience|employment history|education)$/i.test(f.question)
            ? fields[f.history === "roles" ? "experience" : "education"]
            : "")
        : map.find(([re]) => re.test(f.full))?.[1]) ||
    "";
  if (f.options.length && !f.options.some((x) => norm(x) === norm(value)))
    return "";
  return value;
}
