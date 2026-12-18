// Build a browser cover letter from the selected posting and available resume evidence. Shared
// wording comes from the letter configuration.
import copy from "../../server/letter.json";
import { type Data, type Job } from "./api";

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
  const target = title + " role at " + j.company;
  const context = [j.required, j.specialized, j.skills, j.title, j.description]
    .join(" ")
    .toLowerCase();
  // A topic needs both a target signal and a supporting resume action.
  const matches = (expr: string, text: string) =>
    new RegExp("\\b(?:" + expr + ")\\b", "i").test(text);
  const topics = copy.topics.filter(([expr]) => matches(expr, context));
  const words = new Set(terms(context));
  for (const word of "the and for with from this that have are work years experience required skills support team job role".split(
    " ",
  ))
    words.delete(word);
  const candidates = new Map<string, { weight: number; fact: string }>();
  for (const fact of facts) {
    const text = sentence(fact);
    if (!text || candidates.has(text)) continue;
    const hits = focus.filter((s) =>
      fact.toLowerCase().includes(s.toLowerCase()),
    ).length;
    const overlap = [...new Set(terms(fact))].filter((x) =>
      words.has(x),
    ).length;
    const relevant = topics.some((t) => matches(t[1], fact));
    if (!hits && !overlap && !relevant) continue;
    candidates.set(text, {
      weight:
        4 * Number(text.startsWith("By automating ")) +
        3 * hits +
        2 * Number(relevant) +
        Math.min(overlap, 3) +
        Number(/\d/.test(fact)) -
        2 * Number(text.split(",").length >= 3 && !/\d/.test(text)),
      fact,
    });
  }
  const ranked = [...candidates].sort((a, b) => b[1].weight - a[1].weight);
  const selected = ranked.slice(0, brief ? 1 : 2);
  const topic = topics.find((t) =>
    selected.some(([, v]) => matches(t[1], v.fact)),
  );
  if (topic && selected.length === 2 && !matches(topic[1], selected[0][1].fact))
    selected.reverse();
  // Keep the follow-up with the original employer when verified facts
  // support a related task. Reorder evidence along with the prose.
  if (topic && selected.length === 2) {
    const org = employer(p, selected[0][1].fact);
    const follow =
      org &&
      ranked.find(
        ([text, v]) =>
          text !== selected[0][0] &&
          matches(topic[4], v.fact) &&
          employer(p, v.fact) === org,
      );
    if (follow) selected[1] = follow;
  }
  let previous = "";
  const chosen = selected.map(([text, v], i) => {
    const name = employer(p, v.fact);
    if (text.startsWith("I ")) {
      if (name && name !== previous)
        text =
          "At " +
          (/^(U\.S\. |United States )/.test(name) ? "the " : "") +
          name +
          ", " +
          text;
      else if (i && actions.has(text.split(" ")[1]))
        text = "I also " + text.slice(2);
    }
    previous = name;
    return text;
  });
  let intro =
    chosen[0] ||
    (focus.length
      ? "My background includes " + focus.slice(0, 2).join(" and ") + "."
      : "");
  let link = "I’m interested in the " + target + ".";
  if (topic && !brief) {
    if (tone !== "Technical") intro += " " + topic[2];
    link =
      "In the " +
      target +
      ", " +
      (federal ? "I would" : "I’d") +
      " " +
      topic[3] +
      ".";
  } else if (federal)
    link = chosen.length
      ? "I would welcome the opportunity to bring that experience to " +
        j.company +
        "."
      : "I am interested in the position at " + j.company + ".";
  if (federal) intro = intro.replace("can’t", "cannot");
  const body = [chosen[1], link].filter(Boolean).join(" ");
  const closing = casual
    ? "Thanks for your time."
    : "Thank you for your consideration.";
  const greetings: Record<string, string> = copy.greetings;
  return {
    paragraphs: [
      ...(federal ? ["Re — " + heading] : []),
      greetings[tone].replace("{company}", () => j.company),
      intro,
      body,
      closing,
      (casual ? "Best," : "Sincerely,") + "\n" + p.name,
    ].filter(Boolean),
    evidence: selected.map(([, v]) => v.fact),
  };
}
