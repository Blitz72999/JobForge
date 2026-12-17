# Provides a deterministic cover letter when generated prose is unavailable. The fixed wording
# and action verbs come from letter.json.
"""Shape verified actions into prose. Only fixed editorial copy describes future work."""

import json
import re
from pathlib import Path

COPY = json.loads(Path(__file__).with_name("letter.json").read_text(encoding="utf-8"))
ACTIONS = set(COPY["actions"].split())


# Convert suitable resume actions to first person while skipping fragments such as contact
# details or role headings.
def sentence(line):
    line = line.strip().rstrip(".")
    if len(line.split()) < 4 or len(line) > 340 or "|" in line or "@" in line:
        return ""
    verb = line.split()[0].lower()
    result = re.fullmatch(
        r"Automated ([^,.]+), (cutting|reducing|saving|improving) (.+)", line, re.I
    )
    if result:
        action = {
            "cutting": "cut",
            "reducing": "reduced",
            "saving": "saved",
            "improving": "improved",
        }[result[2].lower()]
        return f"By automating {result[1]}, I {action} {result[3]}."
    if verb in ACTIONS:
        line = "I " + verb + " " + line.split(None, 1)[1]
    elif not re.match(r"^(?:I |I’ve |I've |My |We |Our )", line):
        return ""
    return line + ("" if line.endswith(("!", "?")) else ".")


# Use the selected tone and target position to frame the verified work examples.
def letter(p, j, tone, heading, focus, facts):
    federal = tone == "Formal federal"
    brief = tone == "Concise"
    casual = tone == "Conversational"
    target = j["title"] + " position at " + j["company"]
    intro = "I am applying for the " + target + "."
    if casual:
        intro = "I’m interested in the " + target + "."
    elif brief:
        intro = "Please consider me for the " + target + "."
    elif federal:
        intro = "I am applying for the " + j["title"] + " position with " + j["company"] + "."
    elif tone == "Technical":
        intro = "I’m writing about the " + target + "."
    context = " ".join(
        j.get(k, "") for k in ("required", "specialized", "skills", "title", "description")
    ).lower()
    topic = next(
        (
            t
            for part in [j["required"] + " " + j["specialized"], j["title"], context]
            for t in COPY["topics"]
            if re.search(r"\b(?:" + t[0] + r")\b", part, re.I)
        ),
        None,
    )
    words = set(re.findall(r"[a-z0-9+#]{3,}", context)) - set(
        "the and for with from this that have are work years experience required skills support team job role".split()
    )
    candidates = {}
    for index, f in enumerate(facts):
        text = sentence(f)
        if not text:
            continue
        hits = sum(skill.lower() in f.lower() for skill in focus)
        overlap = len(words.intersection(re.findall(r"[a-z0-9+#]{3,}", f.lower())))
        if not (hits or overlap):
            continue
        weight = (
            4 * int(text.startswith("By automating "))
            + 3 * hits
            + min(overlap, 3)
            + int(bool(re.search(r"\d", f)))
        )
        candidates.setdefault(text, (weight, -index, f))
    chosen = sorted(candidates, key=candidates.get, reverse=True)[: 1 if brief else 2]
    if len(chosen) == 2 and chosen[1].startswith("I ") and chosen[1].split()[1] in ACTIONS:
        if chosen[0].startswith("I "):
            chosen[1] = "I also " + chosen[1][2:]
    body = " ".join(chosen)
    tools = " and ".join(focus[:2])
    if tools and (not body or not any(s.lower() in body.lower() for s in focus)):
        body = ("My background includes " + tools + ". " + body).strip()
    if topic and not brief:
        if len(chosen) == 2 and not federal and tone != "Technical" and body.startswith(chosen[0]):
            intro += " " + chosen[0]
            body = chosen[1].replace("I also ", "I ", 1)
        bridge = "At " + j["company"] + ", I’d focus on "
        if federal:
            bridge = "In this position, I would focus on "
        if tone == "Technical":
            bridge = "My technical priority would be "
        body = (body + " " + bridge + topic[1] + ".").strip()
    closing = "Thank you for considering my application."
    if not brief:
        if topic:
            closing = (
                ("I would welcome a conversation about " if federal else "I’d be glad to discuss ")
                + topic[2]
                + ". "
                + closing
            )
        elif tools:
            closing = (
                "I’d welcome the chance to discuss how your team uses " + tools + ". " + closing
            )
        if casual:
            closing = closing.replace(
                "Thank you for considering my application.", "Thanks for your time."
            )
    paragraphs = [
        *(["Re — " + heading] if federal else []),
        COPY["greetings"][tone].replace("{company}", j["company"]),
        intro,
        body,
        closing,
        ("Best," if casual else "Sincerely,") + "\n" + p["name"],
    ]
    return paragraphs, [v[2] for v in sorted(candidates.values(), reverse=True)[: len(chosen)]]
