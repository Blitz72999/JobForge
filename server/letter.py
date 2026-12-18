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
    # Shorten long task lists only for familiar grammatical patterns.
    # A past-tense action remains in the past. Preserve numbers and outcomes.
    training = re.fullmatch(
        r"Administered ([\w.-]+) ([\w -]+) (?:initiatives|campaigns), supporting (?:user )?enrollment, (?:campaign management, )?reporting(?:, and [\w -]+)?",
        line,
        re.I,
    )
    if training:
        return f"I worked on {training[2]} campaigns in {training[1]}, helping with enrollment and reporting."
    tasks = re.fullmatch(
        r"Used (.+?) to (manage|track|document|monitor|review|resolve) ([^,]+), (track|document|monitor|review|resolve|manage) ([^,]+), (.+)",
        line,
        re.I,
    )
    if tasks and not re.search(
        r"\d|saving|reducing|improving|resulting|cutting|increasing", tasks[6], re.I
    ):
        return f"I used {tasks[1]} to {tasks[2]} {tasks[3]} and {tasks[4]} {tasks[5]}."
    if verb in ACTIONS:
        line = "I " + verb + " " + line.split(None, 1)[1]
    elif not re.match(r"^(?:I |I’ve |I've |My |We |Our )", line):
        return ""
    return line + ("" if line.endswith(("!", "?")) else ".")


# Attach a location in the applicant's history only when a unique, explicit
# Title | Employer heading owns the bullet. Never infer it from the posting.
def employer(profile, fact):
    current = ""
    found = []
    for raw in profile.get("experience", "").splitlines():
        line = raw.strip()
        if not line:
            current = ""
        elif "|" in line:
            parts = [part.strip() for part in line.split("|")]
            current = (
                parts[1]
                if len(parts) in (2, 3) and not re.search(r"@|://|\d{4}|^\d", parts[1])
                else ""
            )
        elif line.lstrip("•*- ") == fact:
            found.append(current if line.startswith(("•", "-", "*")) else "")
    return found[0] if len(found) == 1 else ""


def letter(p, j, tone, heading, focus, facts):
    federal = tone == "Formal federal"
    brief = tone == "Concise"
    casual = tone == "Conversational"
    # Soften all-caps job titles without changing acronyms or official headings.
    title = j["title"]
    if title == title.upper():
        title = re.sub(
            r"[A-Z]+", lambda m: m[0].title() if m[0].lower() in COPY["titleWords"] else m[0], title
        )
    target = title + " role at " + j["company"]
    context = " ".join(
        j.get(k, "") for k in ("required", "specialized", "skills", "title", "description")
    ).lower()
    # Require both a job signal and a verified example for a reflection.
    topics = [t for t in COPY["topics"] if re.search(r"\b(?:" + t[0] + r")\b", context, re.I)]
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
        relevant = any(re.search(r"\b(?:" + t[1] + r")\b", f, re.I) for t in topics)
        if not (hits or overlap or relevant):
            continue
        weight = (
            4 * int(text.startswith("By automating "))
            + 3 * hits
            + 2 * relevant
            + min(overlap, 3)
            + int(bool(re.search(r"\d", f)))
            - 2 * int(text.count(",") >= 2 and not re.search(r"\d", text))
        )
        candidates.setdefault(text, (weight, -index, f))
    chosen = sorted(candidates, key=candidates.get, reverse=True)[: 1 if brief else 2]
    selected = [candidates[text][2] for text in chosen]
    topic = next(
        (t for t in topics if any(re.search(r"\b(?:" + t[1] + r")\b", f, re.I) for f in selected)),
        None,
    )
    if (
        topic
        and len(chosen) == 2
        and not re.search(r"\b(?:" + topic[1] + r")\b", selected[0], re.I)
    ):
        chosen.reverse()
        selected.reverse()
    # A related follow-up at the same employer reads more naturally than
    # switching employers mid-example. Keep the original evidence attached.
    if topic and len(selected) == 2 and (org := employer(p, selected[0])):
        for candidate in sorted(candidates, key=candidates.get, reverse=True):
            fact = candidates[candidate][2]
            if (
                candidate != chosen[0]
                and re.search(r"\b(?:" + topic[4] + r")\b", fact, re.I)
                and employer(p, fact) == org
            ):
                chosen[1], selected[1] = candidate, fact
                break
    previous = ""
    for i, fact in enumerate(selected):
        name = employer(p, fact)
        if chosen[i].startswith("I "):
            if name and name != previous:
                article = "the " if name.startswith(("U.S. ", "United States ")) else ""
                chosen[i] = "At " + article + name + ", " + chosen[i]
            elif i and chosen[i].split()[1] in ACTIONS:
                chosen[i] = "I also " + chosen[i][2:]
        previous = name
    opening = chosen[0] if chosen else ""
    if not opening and focus:
        opening = "My background includes " + " and ".join(focus[:2]) + "."
    body = chosen[1] if len(chosen) > 1 else ""
    if topic and not brief:
        if tone != "Technical":
            opening += " " + topic[2]
        lead = "In the " + target + ", " + ("I would" if federal else "I’d")
        link = lead + " " + topic[3] + "."
    else:
        link = "I’m interested in the " + target + "."
        if federal:
            link = (
                "I would welcome the opportunity to bring that experience to " + j["company"] + "."
                if chosen
                else "I am interested in the position at " + j["company"] + "."
            )
    if federal:
        opening = opening.replace("can’t", "cannot")
    body = (body + " " + link).strip()
    paragraphs = [
        *(["Re — " + heading] if federal else []),
        COPY["greetings"][tone].replace("{company}", j["company"]),
        opening,
        body,
        "Thanks for your time." if casual else "Thank you for your consideration.",
        ("Best," if casual else "Sincerely,") + "\n" + p["name"],
    ]
    return paragraphs, selected
