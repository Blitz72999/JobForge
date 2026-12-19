# Match repeated sightings without replacing application records. Preserve
# original pay and URLs so the user can check every estimate and source.
import re
from datetime import date
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit

AMOUNT = r"\$\s?\d[\d,]*(?:\.\d+)?[kK]?(?:\s*(?:-|–|—|to)\s*\$?\d[\d,]*(?:\.\d+)?[kK]?)?"
PERIOD = r"(?:hours?|hrs?|hourly|days?|daily|weeks?|wks?|weekly|bi[ -]?weekly|months?|mos?|monthly|years?|yrs?|yearly|annually|annum)\b"
PAY = AMOUNT + rf"(?:\s*(?:/|per\s+|an?\s+)?\s*{PERIOD})?"
FACTORS = {"hour": 2080, "day": 260, "week": 52, "biweekly": 26, "month": 12, "year": 1}


@lru_cache(4096)
def normalize_pay(text):
    # Only annualize one clearly denominated base-pay range. A bare small
    # number, a non-USD currency or mixed periods should remain unpriced.
    text = text.lower().replace(",", "")
    if re.search(
        r"[£€¥₹]|\b(?:cad|eur|gbp|aud|inr|jpy|nzd|mxn|cny)\b|(?:ca?|au)\$|commission only|bonus only",
        text,
    ):
        return None
    text = re.split(r"\s+(?:plus|\+|bonus|with|including|equity|and benefits)\b|\s+\+\s+", text)[0]
    # Exclude common schedule qualifiers and their numbers from base pay.
    text = re.split(r"\s*\(?\b\d+\s*(?:hours?|hrs?)\s*(?:per|/)\s*(?:week|wk)\b", text)[0]
    unit_names = set()
    for unit in re.findall(r"\b" + PERIOD, text):
        unit_names.add(
            next(
                name
                for name, terms in {
                    "biweekly": ("bi",),
                    "hour": ("h",),
                    "day": ("d",),
                    "week": ("w",),
                    "month": ("mo",),
                    "year": ("y", "ann"),
                }.items()
                if unit.startswith(terms)
            )
        )
    if len(unit_names) > 1:
        return None
    unit = next(iter(unit_names), "year")
    numbers = re.findall(r"(?<![\w.])\d+(?:\.\d+)?k?\b", text)
    if not 1 <= len(numbers) <= 2 or "%" in text:
        return None
    amounts = [float(x.rstrip("k")) * (1000 if x.endswith("k") else 1) for x in numbers]
    if len(amounts) == 2 and numbers[-1].endswith("k") and amounts[0] < 1000:
        amounts[0] *= 1000
    if min(amounts) <= 0 or max(amounts) > 1e9 or unit == "year" and min(amounts) < 1000:
        return None
    factor = FACTORS[unit]
    return dict(
        low=round(min(amounts) * factor),
        high=round(max(amounts) * factor),
        unit=unit,
        factor=factor,
    )


def annual_pay(job):
    text = job.get("salary", "")
    # Older extracts stopped at the number. Recover the period only where
    # the same pay string occurs in the saved description.
    if text and "$" in text and not re.search(PERIOD, text, re.I):
        at = job.get("description", "").find(text)
        if at >= 0:
            m = re.match(PAY, job["description"][at : at + len(text) + 30], re.I)
            if m and m[0].startswith(text):
                text = m[0]
    return normalize_pay(text)


def provider(j):
    return j["source"].split(" · ")[0]


def canonical_url(url):
    if not url:
        return ""
    u = urlsplit(url)
    # Keep job identifiers in query strings and fragments for hosted ATSs.
    params = sorted(
        (k, v)
        for k, v in parse_qsl(u.query)
        if not k.lower().startswith(("utm_", "gclid", "fbclid", "gh_src"))
    )
    return (u.netloc.lower(), u.path.rstrip("/"), urlencode(params), u.fragment)


def employer(s):
    return re.sub(
        r"\W",
        "",
        re.sub(r"\b(?:incorporated|inc|llc|corp|corporation|ltd)\.?$", "", s.lower().strip()),
    )


def shared_text(a, b):
    # A title and city alone cannot distinguish different shifts or teams.
    def words(j):
        return re.findall(r"\w+", j.get("description", "").casefold()[:5000])

    x, y = sorted((words(a), words(b)), key=len)
    if len(x) < 10:
        return len(x) >= 5 and x == y
    if x[:250] == y[: min(250, len(x))]:
        return True

    def shingles(w):
        return set(zip(w, w[1:], w[2:]))

    f, g = shingles(x), shingles(y)
    return len(f & g) >= 0.78 * len(f)


def remember(row, incoming):
    # Only feed imports record sightings. Repeated refreshes with identical
    # provenance do not grow the record or disturb a user's corrections.
    j = row.body
    sources = list(j.get("copies", []))

    def record(a):
        return {k: a.get(k, "") for k in ("source", "url", "requisition", "posted", "salary")}

    original = record(j)
    item = record(incoming)
    if provider(j) != provider(incoming) and not (j["description"] and incoming["description"]):
        item["unconfirmed"] = True

    def identity(a):
        return a["source"], a["requisition"] or canonical_url(a["url"])

    old = next((v for v in sources if identity(v) == identity(item)), None)
    previous = old or (original if identity(original) == identity(item) else None)
    updates = {}
    if previous and previous["posted"] and item["posted"]:
        try:
            before, after = (date.fromisoformat(x["posted"][:10]) for x in (previous, item))
            if (after - before).days >= 7 and after <= date.today():
                trail = j.get("reposts", [])
                event = dict(source=item["source"], before=str(before), after=str(after))
                if event not in trail:
                    updates["reposts"] = [*trail, event][-30:]
        except ValueError:
            pass
    if old:
        item = {k: v or old.get(k, "") for k, v in item.items()}
        sources[sources.index(old)] = item
    elif not previous or item["url"] and item["url"] != original["url"]:
        sources.append(item)
    if sources != j.get("copies", []):
        updates["copies"] = sources[-40:]
    # Keep Adzuna's independent confidence checks and respect edits,
    # imported originals and completed packages. A longer matching employer
    # posting can supply missing detail without losing the first text.
    if (
        provider(j) != "Adzuna"
        and provider(incoming) != "Adzuna"
        and not j.get("manualEntry")
        and not j.get("original")
        and not j.get("manualFields")
        and not j.get("drafts")
        and not j.get("applied")
        and j.get("status") == "Discovered"
        and len(incoming["description"]) > len(j["description"]) + 80
        and (shared_text(j, incoming) or j["url"] and j["url"] == incoming["url"])
    ):
        updates.update(
            description=incoming["description"],
            firstDescription=j.get("firstDescription", j["description"]),
            descriptionSource=incoming["source"],
            analysis=None,
        )
        for key in (
            "required",
            "preferred",
            "skills",
            "education",
            "experience",
            "specialized",
            "salary",
        ):
            if incoming[key] and (not j[key] or key not in j.get("sourceFields", [])):
                updates[key] = incoming[key]
    if updates:
        row.body = {**j, **updates}


def opening_key(j):
    # Existing jobs are grouped for display only. Include location and
    # substantial normalized text, so generic titles cannot cause a merge.
    from hashlib import sha256

    words = re.findall(r"\w+", j.get("description", "").casefold()[:5000])
    if not j.get("location") or len(words) < 18:
        return ""
    terms = [
        employer(j["company"]),
        j["title"],
        j["location"],
        j.get("country", ""),
        j.get("sector", ""),
        " ".join(words[:120]),
    ]
    return sha256("|".join(re.sub(r"\W", "", v.casefold()) for v in terms).encode()).hexdigest()[
        :24
    ]
