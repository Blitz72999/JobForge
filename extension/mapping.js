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
  const map = [
    [/first ?name|given name/, fields.name.split(" ")[0]],
    [
      /last ?name|family name|surname/,
      fields.name.split(" ").slice(1).join(" "),
    ],
    [/full ?name|^name\b/, fields.name],
    [/e ?mail/, fields.email],
    [/phone|mobile/, fields.phone],
    [/street|address|location/, fields.location],
    [/website|portfolio|linkedin|github/, fields.links],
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
