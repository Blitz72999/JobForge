# Provides a deterministic cover letter when generated prose is unavailable. The fixed wording
# and action verbs come from letter.json.
"""Shape verified actions into prose. Only fixed editorial copy describes future work."""

import json
import re
from pathlib import Path

COPY = json.loads(Path(__file__).with_name("letter.json").read_text(encoding="utf-8"))
ACTIONS = set(COPY["actions"].split())
# A product name such as KnowBe4 or Windows 11 is not a measured impact.
MEASURE = re.compile(COPY["measure"], re.I)


def discovery_source(j):
    # Prefer a named publisher from JSearch. Never print arbitrary feed
    # metadata, guessed referral channels or a manual-entry label.
    parts = j.get("source", "").split(" · ")
    if parts[0] == "Company":
        return "your careers site"
    labels = {s.casefold(): s for s in COPY["sources"]}
    for part in reversed(parts) if parts[0] == "JSearch" else parts[:1]:
        if part.strip().casefold() in labels:
            return labels[part.strip().casefold()]
    return ""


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
    # Retain the size of the deployment and distinguish hands-on ownership
    # from supporting a team. Do not invent a reduction in incidents.
    if managed := re.fullmatch(COPY["endpoints"], line, re.I):
        return f"I use {managed[2]} to manage {managed[1]}, deploy patches and address vulnerabilities."
    if rollout := re.fullmatch(COPY["rollout"], line, re.I):
        return f"I helped deploy patches across {rollout[1]} using {rollout[2]}."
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


def letter(p, j, tone, heading, focus, facts, *, federal=False):
    federal = federal or tone == "Formal federal"
    brief = tone == "Concise"
    casual = tone == "Conversational"
    # Soften all-caps job titles without changing acronyms or official headings.
    title = j["title"]
    if title == title.upper():
        title = re.sub(
            r"[A-Z]+", lambda m: m[0].title() if m[0].lower() in COPY["titleWords"] else m[0], title
        )
    target = " ".join((title + " position at " + j["company"]).split())
    source = discovery_source(j)
    opening = (
        f"I found the {target} on {source}." if source else f"I am interested in the {target}."
    )
    if tone == "Confident":
        opening = f"I’m applying for the {target}" + (f" I saw on {source}." if source else ".")
    if casual:
        opening = opening.replace("I found", "I came across").replace("I am", "I’m")
    context = " ".join(
        j.get(k, "") for k in ("required", "specialized", "skills", "title", "description")
    ).lower()
    # Score duties shared by the posting and the resume. One task may be described
    # several ways, so a second endpoint count is still just one example.
    priority = " ".join(j.get(k, "") for k in ("required", "specialized")).lower()

    def matches(pattern, text):
        return bool(re.search(r"\b(?:" + pattern + r")\b", text, re.I))

    duties = [pattern for pattern in COPY["duties"] if matches(pattern, context)]
    required = {pattern for pattern in duties if matches(pattern, priority)}
    # Give the lead duty in the actual announcement an edge over a list
    # of loosely related secondary keywords.
    detail = priority + " " + j.get("description", "")
    ordered = sorted(
        (m.start(), pat)
        for pat in duties
        if (m := re.search(r"\b(?:" + pat + r")\b", detail, re.I))
    )
    emphasis = {pattern: 4 - i for i, (_, pattern) in enumerate(ordered[:2])}
    words = set(re.findall(r"[a-z][a-z0-9+#]{2,}", context)) - set(COPY["stopWords"])
    candidates = {}
    for index, f in enumerate(facts):
        text = sentence(f)
        if not text or text in candidates:
            continue
        # Count only duties still visible after editing a long resume bullet.
        covered = {pattern for pattern in duties if matches(pattern, text)}
        hits = sum(
            matches(re.escape(skill), text)
            for skill in focus
            if skill and skill.lower() not in COPY["stopWords"]
        )
        overlap = words.intersection(re.findall(r"[a-z][a-z0-9+#]{2,}", text.lower()))
        if not (covered or hits or len(overlap) >= 2):
            continue
        # Direct requirements outrank shared vocabulary. A real outcome
        # breaks ties, but a number alone cannot make a bullet eligible.
        weight = (
            16 * bool(required & covered)
            + 6 * bool(covered)
            + max((emphasis.get(x, 0) for x in covered), default=0)
            + min(2, len(covered))
            + 3 * hits
            + min(len(overlap), 3)
            + 2 * int(bool(MEASURE.search(text)))
            + 5 * int(text.startswith("By automating "))
            + 3 * int(text.startswith("I use "))
        )
        candidates[text] = (weight, -index, f, covered)
    ranked = sorted(candidates, key=lambda text: candidates[text][:2], reverse=True)
    chosen = ranked[:1]
    if chosen and not brief:
        first = candidates[chosen[0]][3]
        remaining = required - first
        second = next(
            (
                text
                for text in ranked[1:]
                if candidates[text][3] - first
                and (not remaining or remaining & candidates[text][3])
            ),
            None,
        )
        if second:
            chosen.append(second)
    selected = [candidates[text][2] for text in chosen]
    topic = next(
        (
            t
            for t in COPY["topics"]
            if chosen and matches(t[0], context) and matches(t[1], chosen[0])
        ),
        None,
    )
    previous = ""
    for i, fact in enumerate(selected):
        name = employer(p, fact)
        if chosen[i].startswith("I "):
            if name and name != previous:
                article = "the " if name.startswith(("U.S. ", "United States ")) else ""
                if i and chosen[i].startswith("I use "):
                    chosen[i] = (
                        chosen[i].removesuffix(".") + " at " + article + name.rstrip(".") + "."
                    )
                else:
                    chosen[i] = "At " + article + name + ", " + chosen[i]
            elif i and chosen[i].split()[1] in ACTIONS:
                chosen[i] = "I also " + chosen[i][2:]
        previous = name
    # Keep the opening, accomplishments and closing separate from the
    # contact header, greeting and signature, including sparse drafts.
    # Use an audience only when the posting explicitly says the work
    # serves them. A hiring preference or eligibility list is not a mission.
    audience = next(
        (
            name
            for pattern, name in COPY["audiences"]
            if re.search(
                r"\b(?:support(?:ing|s)?|serv(?:e|es|ing)|services for|services to)\s+(?:our |the )?(?:"
                + pattern
                + r")\b",
                j.get("description", ""),
                re.I,
            )
        ),
        "",
    )
    if audience:
        opening += " I am especially interested in helping your team support " + audience + "."
    if topic:
        opening += " " + topic[2]
    elif focus and not audience:
        opening += (
            " I would particularly enjoy putting my experience with "
            + " and ".join(focus[:2])
            + " to work on your team."
        )
    if not topic and not audience and not focus and chosen:
        opening += (
            " I would like to bring the experience I gained in my previous work to your team."
        )
    body = " ".join(chosen)
    if not body and focus:
        body = "My background includes " + " and ".join(focus[:2]) + "."
    if not body:
        body = "I would welcome the chance to learn more about the work your team needs done."
    thanks = "Thanks for your time." if casual else "Thank you for considering my application."
    if topic and not brief:
        invitation = "I would welcome the opportunity" if federal else "I’d welcome the chance"
        close = invitation + " to discuss how I could " + topic[3] + ". " + thanks
    else:
        close = thanks
    if tone == "Confident" and topic:
        close = "I welcome the chance to discuss how I can " + topic[3] + ". " + thanks
    paragraphs = [
        *(["Re — " + heading] if federal else []),
        COPY["greetings"][tone].replace("{company}", j["company"]),
        opening,
        body,
        close,
        ("Best," if casual else "Sincerely,") + "\n" + p["name"],
    ]
    return paragraphs, selected
