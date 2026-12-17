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
  if (actions.has(verb))
    line = "I " + verb + " " + line.slice(verb.length).trim();
  else if (!/^(?:I |I’ve |I've |My |We |Our )/.test(line)) return "";
  return line + (/[!?]$/.test(line) ? "" : ".");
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
  const target = j.title + " position at " + j.company;
  let intro = "I am applying for the " + target + ".";
  if (casual) intro = "I’m interested in the " + target + ".";
  else if (brief) intro = "Please consider me for the " + target + ".";
  else if (federal)
    intro =
      "I am applying for the " + j.title + " position with " + j.company + ".";
  else if (tone === "Technical")
    intro = "I’m writing about the " + target + ".";
  const context = [j.required, j.specialized, j.skills, j.title, j.description]
    .join(" ")
    .toLowerCase();
  const topic = [[j.required, j.specialized].join(" "), j.title, context]
    .map((part) =>
      copy.topics.find(([expr]) =>
        new RegExp("\\b(?:" + expr + ")\\b", "i").test(part),
      ),
    )
    .find(Boolean);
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
    if (!hits && !overlap) continue;
    candidates.set(text, {
      weight:
        4 * Number(text.startsWith("By automating ")) +
        3 * hits +
        Math.min(overlap, 3) +
        Number(/\d/.test(fact)),
      fact,
    });
  }
  const selected = [...candidates]
    .sort((a, b) => b[1].weight - a[1].weight)
    .slice(0, brief ? 1 : 2);
  const chosen = selected.map(([text]) => text);
  if (
    chosen.length === 2 &&
    chosen[0].startsWith("I ") &&
    chosen[1].startsWith("I ") &&
    actions.has(chosen[1].split(" ")[1])
  )
    chosen[1] = "I also " + chosen[1].slice(2);
  let body = chosen.join(" ");
  const tools = focus.slice(0, 2).join(" and ");
  if (
    tools &&
    (!body || !focus.some((s) => body.toLowerCase().includes(s.toLowerCase())))
  )
    body = ("My background includes " + tools + ". " + body).trim();
  if (topic && !brief) {
    if (
      chosen.length === 2 &&
      !federal &&
      tone !== "Technical" &&
      body.startsWith(chosen[0])
    ) {
      intro += " " + chosen[0];
      body = chosen[1].replace(/^I also /, "I ");
    }
    let bridge = "At " + j.company + ", I’d focus on ";
    if (federal) bridge = "In this position, I would focus on ";
    if (tone === "Technical") bridge = "My technical priority would be ";
    body = (body + " " + bridge + topic[1] + ".").trim();
  }
  let closing = "Thank you for considering my application.";
  if (!brief) {
    if (topic)
      closing =
        (federal
          ? "I would welcome a conversation about "
          : "I’d be glad to discuss ") +
        topic[2] +
        ". " +
        closing;
    else if (tools)
      closing =
        "I’d welcome the chance to discuss how your team uses " +
        tools +
        ". " +
        closing;
    if (casual)
      closing = closing.replace(
        "Thank you for considering my application.",
        "Thanks for your time.",
      );
  }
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
