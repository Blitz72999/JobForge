# Incremental desktop synchronization. A fixed upper cursor bounds each pass
# while scheduled jobs continue to arrive. The next pass catches concurrent
# updates. A changed profile or filter policy invalidates the entire snapshot.
import json
from datetime import date
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import text

from . import description_quality, expiration, posting_recovery
from .db import latest
from .jobs import match
from .openings import annual_pay, opening_key
from .workflow import federal, settings

PAGE = 250


def current(db):
    return db.scalar(text("SELECT coalesce(max(seq),0) FROM job_changes"))


def plan(db, token, p, s):
    # Only inputs affecting listing details need a new baseline. Other
    # settings and activities can refresh without another full catalog read.
    policy = {
        k: s[k]
        for k in (
            "weights",
            "threshold",
            "base",
            "homeState",
            "radius",
            "minimum",
            "remote",
            "extras",
            "possibleDays",
            "retentionDays",
        )
    }
    key = sha256(
        json.dumps(
            ["retire-adzuna-v1", date.today().isoformat(), p, policy], sort_keys=True
        ).encode()
    ).hexdigest()[:24]
    prior, _, cursor = token.partition(".")
    until = current(db)
    valid = prior == key and cursor.isdecimal() and len(cursor) < 20 and int(cursor) <= until
    return dict(key=key, after=int(cursor) if valid else 0, until=until, reset=not valid)


def listing(j, stamp, p, s):
    report = match(j, p, s)
    reason = report.get("descriptionIssue", "") if report else description_quality.issue(j)
    return dict(
        j,
        # Omit obsolete queue payloads from retained records during sync.
        localOptions=[],
        employerCheck={k: v for k, v in j.get("employerCheck", {}).items() if k != "options"},
        descriptionIssue=reason,
        canCheckPublic=bool(reason and posting_recovery.can_check(j)),
        report=report,
        federal=federal(j),
        expiry=expiration.availability(j, stamp, s),
        annualPay=annual_pay(j),
        openingKey=opening_key(j),
    )


def page(db, after, until, key=""):
    p = latest(db, "profile")
    s = settings(db)
    if key and plan(db, "", p, s)["key"] != key:
        raise HTTPException(
            409, "Profile or settings changed during refresh. Reload to recalculate matches."
        )
    # Look up only changed primary keys. Never read original upload bytes.
    changes = db.execute(
        text("""SELECT c.seq,c.job,r.stamp,r.body
       FROM job_changes c LEFT JOIN records r ON r.id=c.job AND r.kind='job'
       WHERE c.seq>:after AND c.seq<=:until ORDER BY c.seq LIMIT :limit"""),
        dict(after=after, until=until, limit=PAGE),
    ).all()
    jobs = []
    removed = []
    for seq, job, stamp, body in changes:
        if body is None:
            removed.append(job)
        else:
            jobs.append(dict(listing(json.loads(body), stamp, p, s), id=job, stamp=stamp))
    return dict(jobs=jobs, removed=removed, after=changes[-1][0] if len(changes) == PAGE else until)
