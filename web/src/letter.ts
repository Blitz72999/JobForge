// Build a browser cover letter from the selected posting and available resume evidence. Shared
// wording comes from the letter configuration.
import copy from "../../server/letter.json";
import { type Data, type Job } from "./api";

// Shared provider names prevent a pasted note or tracking URL from turning
// into the discovery source. JSearch can also retain the original publisher.
export function discoverySource(j: Job) {
  const parts = (j.source || "").split(" · ");
  if (parts[0] === "Company") return "your careers site";
  for (const part of parts[0] === "JSearch"
    ? parts.reverse()
    : parts.slice(0, 1)) {
    const label = copy.sources.find(
      (x) => x.toLowerCase() === part.trim().toLowerCase(),
    );
    if (label) return label;
  }
  return "";
}
const measured = new RegExp(copy.measure, "i");
const actions = new Set(copy.actions.split(" "));
const terms = (s: string) => s.toLowerCase().match(/[a-z0-9+#]{3,}/g) || [];
function sentence(raw: string) {
  let line = raw.trim().replace(/\.+$/, "");
  if (line.split(/\s+/).length < 4 || line.length > 340 || /[|@]/.test(line))
    return "";
  const verb = line.split(/\s+/)[0].toLowerCase();
  const result = line.match(
    /^Automated ([^,.]+), (cutting|reducing|saving|improving) (.+)$/i,
  );
  if (result) {
    const action: Record<string, string> = {
      cutting: "cut",
      reducing: "reduced",
      saving: "saved",
      improving: "improved",
    };
    return (
      "By automating " +
      result[1] +
      ", I " +
      action[result[2].toLowerCase()] +
      " " +
      result[3] +
      "."
    );
  }
  // Match the desktop editor. Shorten a task list only when the grammar
  // is clear and the omitted portion has no measured result.
  // Keep quantified scope and supporting roles intact when shortening lists.
  const managed = line.match(new RegExp(copy.endpoints, "i"));
  if (managed)
    return `I use ${managed[2]} to manage ${managed[1]}, deploy patches and address vulnerabilities.`;
  const rollout = line.match(new RegExp(copy.rollout, "i"));
  if (rollout)
    return `I helped deploy patches across ${rollout[1]} using ${rollout[2]}.`;
  const training = line.match(
    /^Administered ([\w.-]+) ([\w -]+) (?:initiatives|campaigns), supporting (?:user )?enrollment, (?:campaign management, )?reporting(?:, and [\w -]+)?$/i,
  );
  if (training)
    return `I worked on ${training[2]} campaigns in ${training[1]}, helping with enrollment and reporting.`;
  const tasks = line.match(
    /^Used (.+?) to (manage|track|document|monitor|review|resolve) ([^,]+), (track|document|monitor|review|resolve|manage) ([^,]+), (.+)$/i,
  );
  if (
    tasks &&
    !/\d|saving|reducing|improving|resulting|cutting|increasing/i.test(tasks[6])
  )
    return `I used ${tasks[1]} to ${tasks[2]} ${tasks[3]} and ${tasks[4]} ${tasks[5]}.`;
  if (actions.has(verb))
    line = "I " + verb + " " + line.slice(verb.length).trim();
  else if (!/^(?:I |I’ve |I've |My |We |Our )/.test(line)) return "";
  return line + (/[!?]$/.test(line) ? "" : ".");
}

// Only use a unique, explicitly attributed bullet for employer context.
function employer(p: Data, fact: string) {
  let current = "";
  const found: string[] = [];
  for (const raw of (p.experience || "").split("\n")) {
    const line = raw.trim();
    if (!line) current = "";
    else if (line.includes("|")) {
      const parts = line.split("|").map((part: string) => part.trim());
      current =
        [2, 3].includes(parts.length) && !/@|:\/\/|\d{4}|^\d/.test(parts[1])
          ? parts[1]
          : "";
    } else if (line.replace(/^[•* -]+/, "") === fact)
      found.push(/^[•*-]/.test(line) ? current : "");
  }
  return found.length === 1 ? found[0] : "";
}

export function letter(
  p: Data,
  j: Job,
  tone: string,
  heading: string,
  focus: string[],
  facts: string[],
) {
  const federal = tone === "Formal federal",
    brief = tone === "Concise",
    casual = tone === "Conversational";
  const title =
    j.title === j.title.toUpperCase()
      ? j.title.replace(/[A-Z]+/g, (w: string) =>
          copy.titleWords.includes(w.toLowerCase())
            ? w[0] + w.slice(1).toLowerCase()
            : w,
        )
      : j.title;
  const target = (title + " position at " + j.company)
    .replace(/\s+/g, " ")
    .trim();
  const source = discoverySource(j);
  let intro = source
    ? `I found the ${target} on ${source}.`
    : `I am interested in the ${target}.`;
  if (casual)
    intro = intro.replace("I found", "I came across").replace("I am", "I’m");
  const context = [j.required, j.specialized, j.skills, j.title, j.description]
    .join(" ")
    .toLowerCase();
  // A topic needs both a target signal and a supporting resume action.
  const matches = (expr: string, text: string) =>
    new RegExp("\\b(?:" + expr + ")\\b", "i").test(text);
  // Use the same duty groups as the desktop. A larger number or a
  // second employer cannot turn repeated work into a new qualification.
  const priority = [j.required, j.specialized].join(" ");
  const detail = priority + " " + (j.description || "");
  const duties = copy.duties.filter((pattern) => matches(pattern, context));
  const required = duties.filter((pattern) => matches(pattern, priority));
  const position = (pattern: string) =>
    detail.search(new RegExp("\\b(?:" + pattern + ")\\b", "i"));
  const lead = duties
    .filter((pattern) => position(pattern) >= 0)
    .sort((a, b) => position(a) - position(b))
    .slice(0, 2);
  const words = new Set(
    terms(context).filter(
      (w) => /^[a-z]/.test(w) && !copy.stopWords.includes(w),
    ),
  );
  const candidates = new Map<
    string,
    { fact: string; weight: number; covered: string[] }
  >();
  for (const fact of facts) {
    const text = sentence(fact);
    if (!text || candidates.has(text)) continue;
    const covered = duties.filter((pattern) => matches(pattern, text));
    const hits = focus.filter(
      (skill) =>
        skill &&
        !copy.stopWords.includes(skill.toLowerCase()) &&
        matches(skill.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), text),
    ).length;
    const overlap = [...new Set(terms(text))].filter((w) =>
      words.has(w),
    ).length;
    if (!covered.length && !hits && overlap < 2) continue;
    const weight =
      16 * Number(covered.some((x) => required.includes(x))) +
      6 * Number(!!covered.length) +
      Math.max(0, ...lead.map((x, i) => (covered.includes(x) ? 4 - i : 0))) +
      Math.min(2, covered.length) +
      3 * hits +
      Math.min(overlap, 3) +
      2 * Number(measured.test(text)) +
      5 * Number(text.startsWith("By automating ")) +
      3 * Number(text.startsWith("I use "));
    candidates.set(text, { fact, weight, covered });
  }
  const ranked = [...candidates].sort((a, b) => b[1].weight - a[1].weight);
  const selected = ranked.slice(0, 1);
  if (selected.length && !brief) {
    const first = selected[0][1].covered;
    const remaining = required.filter((x) => !first.includes(x));
    const second = ranked
      .slice(1)
      .find(([, v]) =>
        v.covered.some(
          (x) =>
            !first.includes(x) && (!remaining.length || remaining.includes(x)),
        ),
      );
    if (second) selected.push(second);
  }
  const topic = copy.topics.find(
    (t) =>
      selected.length &&
      matches(t[0], context) &&
      matches(t[1], selected[0][0]),
  );
  let previous = "";
  const chosen = selected.map(([text, v], i) => {
    const name = employer(p, v.fact);
    if (text.startsWith("I ")) {
      if (name && name !== previous) {
        const org =
          (/^(U\.S\. |United States )/.test(name) ? "the " : "") + name;
        text =
          i && text.startsWith("I use ")
            ? text.replace(/\.$/, "") + " at " + org.replace(/\.$/, "") + "."
            : "At " + org + ", " + text;
      } else if (i && actions.has(text.split(" ")[1]))
        text = "I also " + text.slice(2);
    }
    previous = name;
    return text;
  });
  // Separate the three body paragraphs from the greeting and signature.
  // Match a service relationship, never a hiring preference or hiring path.
  const audience = copy.audiences.find(([pattern]) =>
    matches(
      "(?:support(?:ing|s)?|serv(?:e|es|ing)|services for|services to)\\s+(?:our |the )?(?:" +
        pattern +
        ")",
      j.description || "",
    ),
  )?.[1];
  if (audience)
    intro +=
      " I am especially interested in helping your team support " +
      audience +
      ".";
  if (topic) intro += " " + topic[2];
  else if (focus.length && !audience)
    intro +=
      " I would particularly enjoy putting my experience with " +
      focus.slice(0, 2).join(" and ") +
      " to work on your team.";
  if (!topic && !audience && !focus.length && chosen.length)
    intro +=
      " I would like to bring the experience I gained in my previous work to your team.";
  const examples =
    chosen.join(" ") ||
    (focus.length
      ? "My background includes " + focus.slice(0, 2).join(" and ") + "."
      : "");
  const thanks = casual
    ? "Thanks for your time."
    : "Thank you for considering my application.";
  const close =
    topic && !brief
      ? (federal
          ? "I would welcome the opportunity"
          : "I’d welcome the chance") +
        " to discuss how I could " +
        topic[3] +
        ". " +
        thanks
      : thanks;
  const body =
    examples ||
    "I would welcome the chance to learn more about the work your team needs done.";
  const greetings: Record<string, string> = copy.greetings;
  return {
    paragraphs: [
      ...(federal ? ["Re — " + heading] : []),
      greetings[tone].replace("{company}", () => j.company),
      intro,
      body,
      close,
      (casual ? "Best," : "Sincerely,") + "\n" + p.name,
    ].filter(Boolean),
    evidence: selected.map(([, v]) => v.fact),
  };
}
