# Interpret older stored schedule fields offline. The section parser is also used
# by posting_recovery for new descriptions captured from public pages or Firefox.
import re

HOURS = re.compile(r"\b(full|part)[ -]?time\b", re.I)
TYPE = re.compile(
    r"\b(permanent(?! residen)|temporary|contract(?! (?:award|management|requirements))|internship)\b",
    re.I,
)


def enrich(job):
    # Earlier imports placed both contract fields into employment.
    text = "\n".join([job.employment, job.title, job.description])
    if not job.schedule and (hours := HOURS.search(text)):
        job.schedule = hours[1].capitalize() + "-time"
    if not job.appointment and (kind := TYPE.search(text)):
        job.appointment = kind[1].capitalize()
    if not job.employment:
        job.employment = job.schedule or job.appointment
    if not job.mode:
        workplace = re.search(
            r"\b(?:hybrid|on[- ]?site|remote(?! (?:access|support|desktop|management|control))|work from home)\b",
            job.title + "\n" + job.location + "\n" + job.description,
            re.I,
        )
        if workplace:
            job.mode = {"hybrid": "Hybrid", "remote": "Remote", "work from home": "Remote"}.get(
                workplace[0].lower(), "On-site"
            )


# Keep bullets under their nearest heading and stop at unrelated sections such as benefits.
def qualifications(job):
    """Keep the bullets below a pasted heading, stopping at the next section."""
    sections = {"required": [], "preferred": []}
    active = ""
    for raw in job.description.splitlines():
        line = raw.strip().strip("•*- ").strip()
        if not line:
            continue
        heading = re.fullmatch(
            r"(?:(?P<pref>preferred|desired|nice to have)|minimum|basic|required)?\s*"
            r"(?:qualifications|requirements|skills|experience|what you bring|what you need)?\s*:?",
            line,
            re.I,
        )
        if heading and line != ":":
            active = "preferred" if heading["pref"] else "required"
        elif line.endswith(":") or re.fullmatch(
            r"(?:job |key )?(?:responsibilities|duties|benefits|compensation|about us|what we offer|what you.ll do|how to apply|salary|overview|equal opportunity.*)",
            line,
            re.I,
        ):
            active = ""
        elif active:
            sections[active].append(line)
    for field, entries in sections.items():
        if entries and not getattr(job, field):
            setattr(job, field, "\n".join(entries)[:4000])
