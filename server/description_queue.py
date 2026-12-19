# Background enrichment for Windows. Queue membership follows current job records,
# so deleting or protecting a job also cancels its pending work without a migration.
import logging
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Event, Thread
from xml.etree.ElementTree import ParseError

import httpx
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from . import enrichment, expiration, public_sources
from . import enrichment_stats as stats
from .db import Record, Session, add, audit, latest
from .employer_pages import DAY, SITES, Interrupted, PublicPages
from .job_management import corrected, reparse
from .profile import Input
from .workflow import mutex, search_lock, settings

wake = Event()
paused = Event()
active = set()
PREF = "description_queue"
BATCH = 12
HOURLY = 360
MAX_HOURLY = 1000
SWITCHES = ("local", "boards_enabled", "public", "adzuna_pages", "discover")


class CheckLimit(Input):
    limit: int = Field(strict=True, ge=1, le=MAX_HOURLY)


def set_limit(db, request):
    # Keep the existing rolling timestamps and all source and pause choices.
    # An older installation has no limit key and inherits the new default.
    add(db, PREF, {**latest(db, PREF), "limit": request.limit})
    return dict(
        limit=request.limit, message=f"Saved a limit of {request.limit} checks per rolling hour."
    )


def cadence(limit):
    # Spread full batches across the hour. A small limit should still wake
    # regularly to notice newly eligible jobs and expiring reservations.
    return min(300, 3600 * BATCH / limit)


def config_for(db):
    config = settings(db)
    prefs = latest(db, PREF)
    config.update({name: prefs.get(name, True) for name in SWITCHES})
    config["directory"] = public_sources.directory(db, config)
    config["blocks"] = latest(db, "description_cooldowns")
    return config


def recent_checks(db):
    # Reuse one small record across launches. The rolling window counts job
    # checks rather than HTTP requests, which are paced separately per host.
    return [t for t in latest(db, "description_window").get("times", []) if t > time.time() - 3600]


def jobs(db):
    # Filter in SQLite before decoding potentially thousands of unrelated descriptions.
    return db.scalars(
        select(Record)
        .where(Record.kind == "job", Record.body["source"].as_string() == "Adzuna")
        .order_by(Record.id)
    )


def status(row, config, now):
    job = row.body
    if job.get("fullDescription"):
        return "complete"
    if not enrichment.eligible(job) or expiration.availability(job, row.stamp, config)[
        "label"
    ].startswith("Expired"):
        return "protected"
    info = job.get("employerCheck", {})
    if row.id in active:
        return "processing"
    if info.get("options") or job.get("localOptions") or info.get("state") == "review":
        return "review"
    # A new verified feed can unblock a missing description without revisiting
    # the same blocked page. Older records lack HTTP metadata, so keep their
    # existing schedule unless the saved reason identifies a definitive miss.
    state = info.get("state")
    if not state and info.get("reason", "").startswith(
        (
            "No matching title",
            "The employer requisition",
            "Could not confirm",
            "Multiple",
            "Several",
        )
    ):
        state = stats.outcome(info["reason"], [])[0]
    # Existing backlogs may have seen only Adzuna. A new independent route
    # can run immediately without reopening the restricted aggregator page.
    company = enrichment.role(job)[0]
    new_board = set(config["directory"].get(company, [])) - set(info.get("boards", []))
    new_site = config["public"] and company in SITES and info.get("source") == stats.PUBLIC
    # A saved deadline for a now-disabled website should not strand a
    # public-page-only job in the cooldown count. Keep review options intact.
    if not config.get("adzuna_pages", True) and not public_sources.supported(job, config):
        return "unsupported"
    if not (new_board or new_site):
        if state in ("waitingSource", "missing", "restricted"):
            return state
        if state == "deferred" and info.get("after", 0) > now:
            # Older queues saved just the first site's deadline. Let a
            # different expired route run without repeating completed checks.
            tried = info.get("source", "").split(" → ")[:-1]
            if any(
                method not in tried and 0 < config["blocks"].get(host, 0) <= now
                for host, method, _ in public_sources.routes(job, config)
            ):
                return "waiting"
            return "deferred"
    if not public_sources.supported(job, config):
        return "unsupported"
    # Derive deferred status directly from live deadlines. Thousands of jobs
    # can wait on one host without reserving slots or rewriting their records.
    if (
        config.get("blocks")
        and (info.get("after", 0) <= now or state == "deferred")
        and info.get("attempts", 0) < 3
    ):
        routes = list(public_sources.routes(job, config))
        if routes and all(config["blocks"].get(host, 0) > now for host, _, _ in routes):
            return "deferred"
    if (new_board or new_site) and state in ("deferred", "restricted", "missing", "waitingSource"):
        return "waiting"
    if info.get("attempts", 0) >= 3:
        return "unavailable"
    return "retry" if info.get("after", 0) > now else "waiting"


ISSUES = {"retry", "deferred", "missing", "restricted", "review", "waitingSource", "unavailable"}


def diagnostic(row, state, config):
    j = row.body
    info = j.get("employerCheck", {})
    if state == "deferred" and config["blocks"]:
        deadlines = [
            (config["blocks"].get(host, 0), host) for host, _, _ in public_sources.routes(j, config)
        ]
        if deadlines and min(deadlines)[0] > time.time():
            until, host = min(deadlines)
            info = dict(
                info, source=host, after=until, reason="Source cooling down", state="deferred"
            )
    reason = (
        info.get("reason")
        or j.get("enrichment", {}).get("reason")
        or "Earlier check · reason unavailable"
    )
    if not info.get("state") and reason == "Public job data was unavailable or unreadable.":
        reason = "Earlier check · HTTP details unavailable"
    return dict(
        id=row.id,
        company=j["company"],
        title=j["title"],
        location=j.get("location", ""),
        state=state,
        reason=reason,
        source=info.get("source")
        or (stats.LOCAL if j.get("localOptions") else "Earlier check · source unknown"),
        attempts=info.get("attempts", 0),
        after=info.get("after") if state in {"retry", "deferred"} else None,
    )


def issues(db, state, reason, page):
    # Keep long texts, options and URLs out of the paginated diagnostics.
    config = config_for(db)
    now = time.time()
    items = []
    for row in jobs(db):
        current = status(row, config, now)
        if current not in ISSUES or (state and current != state):
            continue
        item = diagnostic(row, current, config)
        if not reason or item["reason"] == reason:
            items.append(item)
    items.sort(key=lambda item: (item["after"] or float("inf"), item["id"]))
    return dict(items=items[(page - 1) * 25 : page * 25], total=len(items))


def source_health(db, config, now, ready, cooling):
    # Show actual host cooldowns separately from job-level retry counts.
    # Older installations may have saved only a deadline without a reason.
    saved = latest(db, "description_health")
    hosts = (
        set(ready)
        | set(cooling)
        | set(saved)
        | set(config["blocks"])
        | {stats.LOCAL, public_sources.PUBLIC_HOST}
    )
    hosts.update(public_sources.API_HOSTS.values())
    return [
        dict(
            host=host,
            **saved.get(host, {}),
            ready=ready[host],
            cooling=cooling[host],
            remaining=max(0, int(config["blocks"].get(host, 0) - now)),
        )
        for host in sorted(hosts)
    ]


def summary(db):
    config = config_for(db)
    now = time.time()
    counts = Counter()
    latest_stats = latest(db, stats.KEY)
    review = partial = 0
    ready, cooling = Counter(), Counter()
    only_public = 0
    reasons = Counter()
    for row in jobs(db):
        state = status(row, config, now)
        counts[state] += 1
        # Count each job once per usable host. A single job can have
        # several sources, so host totals are not the queue size.
        if state in ("waiting", "deferred"):
            hosts = {h for h, _, _ in public_sources.routes(row.body, config)}
            if state == "deferred" and hosts == {public_sources.PUBLIC_HOST}:
                only_public += 1
            for host in hosts:
                if config["blocks"].get(host, 0) > now:
                    cooling[host] += 1
                elif state == "waiting":
                    ready[host] += 1
        partial += state != "complete"
        if state in ISSUES:
            reasons[diagnostic(row, state, config)["reason"]] += 1
        if state not in ("complete", "protected") and (
            row.body.get("localOptions") or row.body.get("employerCheck", {}).get("options")
        ):
            review += 1
    return dict(
        counts=counts,
        partial=partial,
        withOptions=review,
        reasons=dict(reasons.most_common()),
        health=source_health(db, config, now, ready, cooling),
        searchBusy=search_lock.locked(),
        onlyPublic=only_public,
        performance={
            name: latest_stats.get(name, {"checked": 0, "enriched": 0}) for name in stats.SOURCES
        },
        checked=len(recent_checks(db)),
        limit=latest(db, PREF).get("limit", HOURLY),
        maximum=MAX_HOURLY,
        feeds=sorted(set(latest(db, public_sources.DIRECTORY).values())),
        switches={k: config[k] for k in SWITCHES},
        paused=latest(db, PREF).get("paused", False),
    )


def group_key(job):
    # Identical syndicated excerpts can share a review, but the user must still
    # confirm which individual locations correspond to the employer posting.
    return (*enrichment.role(job), job["description"])


def review_groups(db):
    config = config_for(db)
    groups = {}
    for row in jobs(db):
        j = row.body
        if status(row, config, time.time()) in ("protected", "complete") or not j.get(
            "description"
        ):
            continue
        group = groups.setdefault(
            group_key(j),
            dict(
                company=j["company"],
                title=j["title"],
                excerpt=j["description"],
                jobs=[],
                options={},
            ),
        )
        if j.get("employerCheck", {}).get("state") == "review":
            group["manualReview"] = True
        group["jobs"].append(dict(id=row.id, location=j["location"], stamp=row.stamp))
        for option in [*j.get("localOptions", []), *j.get("employerCheck", {}).get("options", [])]:
            group["options"][option["url"]] = option
    result = []
    for group in groups.values():
        if len(group["jobs"]) > 1 or group["options"] or group.get("manualReview"):
            group["options"] = list(group["options"].values())
            group["token"] = review_token(group)
            result.append(group)
    return sorted(result, key=lambda g: -len(g["jobs"]))


def review_token(group):
    # Invalidate a pending confirmation if locations or group membership changed.
    return sha256(
        repr((enrichment.role(group), group["excerpt"], group["jobs"])).encode()
    ).hexdigest()


class Approval(Input):
    ids: list[int] = Field(min_length=1, max_length=500)
    token: str
    description: str = Field(min_length=1, max_length=48000)
    url: str = ""


def approve(db, request):
    # Validate the group and the exact employer text again under the write lock.
    # Never trust an arbitrary client URL as a source for a reviewed description.
    group = next((g for g in review_groups(db) if g["token"] == request.token), None)
    if not group or not set(request.ids).issubset({j["id"] for j in group["jobs"]}):
        raise HTTPException(409, "The listings changed. Reload the group and review again.")
    text = request.description.strip()
    if len(text) <= len(group["excerpt"]):
        raise HTTPException(422, "Provide a longer, complete job description.")
    if request.url and not any(
        o["url"] == request.url and o["description"].strip() == text for o in group["options"]
    ):
        raise HTTPException(409, "The employer posting changed. Review again.")
    for identity in set(request.ids):
        row = db.get(Record, identity)
        job = row.body
        try:
            fields = reparse(job, text)
        except ValueError as exc:
            raise HTTPException(422, "Check the posting for invalid fields.") from exc
        origin = dict(excerpt=job["description"])
        if request.url:
            origin.update(url=request.url, source=job["company"] + " · reviewed")
        row.body = dict(
            job,
            **fields,
            employerCheck={},
            fullDescription=True,
            enrichment=origin,
            manualFields=sorted(corrected(job) | {"description"}),
        )
    message = f"Adzuna · Applied reviewed description to {len(set(request.ids))} listings"
    audit(db, message)
    return dict(message=message)


def control(db, action):
    # Manual runs still honor cooldowns. A deliberate retry can reopen exhausted
    # jobs after a day, without sending any requests for unsupported employers.
    if action in SWITCHES:
        prefs = latest(db, PREF)
        add(db, PREF, {**prefs, action: not prefs.get(action, True)})
        return "Source preference saved."
    if action in ("pause", "resume"):
        value = action == "pause"
        add(db, PREF, {**latest(db, PREF), "paused": value})
        if value:
            paused.set()
        else:
            paused.clear()
    if action in ("run", "retry"):
        if latest(db, PREF).get("paused"):
            return "Resume employer checks first."
        if action == "run":
            result = (
                enrichment.enrich(db)
                if latest(db, PREF).get("local", True)
                else {"message": "Local comparison off"}
            )
            return result["message"] + " · Employer checks queued for eligible jobs."
        count = 0
        for row in jobs(db):
            info = row.body.get("employerCheck", {})
            if (
                enrichment.eligible(row.body)
                and info.get("state", "retry") == "retry"
                and info.get("attempts", 0) >= 3
                and info.get("after", 0) <= time.time()
            ):
                count += 1
                row.body = dict(row.body, employerCheck={**info, "attempts": 0})
        return f"Requeued {count} exhausted listings past their cooldown."
    return "Employer checks paused." if action == "pause" else "Employer checks resumed."


def commit(snapshot, donor, reason, options, trace=(), failure=None, boards=()):
    # Never hold a database lock during network I/O. Recheck the original job
    # and pause flag under a write lock before replacing any inferred fields.
    identity, stamp, original = snapshot
    with mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = db.get(Record, identity)
        if (
            not row
            or row.kind != "job"
            or row.stamp != stamp
            or row.body != original
            or paused.is_set()
            or latest(db, PREF).get("paused")
            or expiration.availability(row.body, row.stamp, settings(db))["label"].startswith(
                "Expired"
            )
            or not enrichment.eligible(row.body)
        ):
            return False
        job = row.body
        if donor:
            try:
                fields = reparse(job, donor["description"])
            except ValueError:
                reason = "The employer description could not be parsed."
            else:
                # Remember only board IDs backed by a confirmed live match.
                # Never edit the user's configured board list.
                line = donor.get("board")
                prefs = latest(db, PREF)
                if (
                    line
                    and prefs.get("discover", True)
                    and line not in settings(db)["boards"].splitlines()
                ):
                    directory = latest(db, public_sources.DIRECTORY)
                    company = enrichment.role(job)[0]
                    if directory.get(company) != line:
                        add(db, public_sources.DIRECTORY, {**directory, company: line})
                row.body = dict(
                    job,
                    **fields,
                    fullDescription=True,
                    manualFields=sorted(corrected(job)),
                    employerCheck={},
                    enrichment=dict(
                        source=line
                        or (
                            "Adzuna public posting"
                            if donor["url"].startswith("https://www.adzuna.com/")
                            else job["company"] + " careers"
                        ),
                        url=donor["url"],
                        excerpt=job["description"],
                    ),
                )
                winner = (
                    line.split()[0]
                    if line
                    else (
                        stats.PUBLIC
                        if donor["url"].startswith("https://www.adzuna.com/")
                        else stats.EMPLOYER
                    )
                )
                host = public_sources.API_HOSTS.get(winner)
                if winner == stats.PUBLIC:
                    host = public_sources.PUBLIC_HOST
                elif winner == stats.EMPLOYER and enrichment.role(job)[0] in SITES:
                    host = SITES[enrichment.role(job)[0]][0]
                if host:
                    stats.health(db, host, success=time.time())
                stats.record(db, trace, winner)
                return True
        state, reason, delay = failure or stats.outcome(reason, options)
        attempts = job.get("employerCheck", {}).get("attempts", 0)
        checked = list(trace)
        if state == "deferred":
            checked = checked[:-1]
        else:
            attempts += 1
        stats.record(db, checked)
        if attempts >= 3 and state == "retry":
            delay = max(delay, DAY)

        old = job.get("employerCheck", {})
        retired = set(old.get("retiredBoards", []))
        terminal = state in ("missing", "restricted", "waitingSource")
        if terminal:
            retired.update(boards)
        row.body = dict(
            job,
            employerCheck=dict(
                retiredBoards=sorted(retired),
                retiredPage=terminal or old.get("retiredPage", False),
                attempts=attempts,
                options=options,
                reason=reason,
                state=state,
                source=" → ".join(trace),
                boards=boards,
                after=time.time() + delay if delay else 0,
            ),
        )
        return False


def batch(pages, stop):
    if paused.is_set():
        return
    # A feed refresh holds the search lock. Recheck soon after it ends.
    if search_lock.locked():
        return 10
    with Session() as db:
        prefs = latest(db, PREF)
        if prefs.get("paused"):
            return
        limit = prefs.get("limit", HOURLY)
        capacity = min(BATCH, limit - len(recent_checks(db)))
        if capacity <= 0:
            return cadence(limit)
        config = config_for(db)
        now = time.time()
        todo = []
        peers = Counter()
        groups = defaultdict(list)
        candidates = []
        # One employer page cannot establish which of two identical postings
        # in the same city it represents. Offer it for explicit review instead.
        for row in jobs(db):
            state = status(row, config, now)
            if state in ISSUES or state == "waiting":
                peers[group_key(row.body), enrichment.place(row.body)] += 1
            if state == "waiting":
                # A blocked aggregator cannot consume the first twelve slots
                # while a later job has an independent employer route.
                routes = list(public_sources.routes(row.body, config))
                ready = [m for host, m, _ in routes if config["blocks"].get(host, 0) <= now]
                priority = 0 if any(m != stats.PUBLIC for m in ready) else 1 if ready else 2
                snapshot = (row.id, row.stamp, row.body)
                group = enrichment.copy_key(row.body)
                if group:
                    group = (group, tuple(routes))
                    groups[group].append(snapshot)
                    if len(groups[group]) > 1:
                        continue
                candidates.append((priority, snapshot, group))
        copies = {}
        for _, snapshot, group in sorted(candidates, key=lambda x: x[0])[:capacity]:
            todo.append(snapshot)
            copies[snapshot[0]] = groups[group][1:] if group else []

    def check(snapshot):
        # Reserve before network I/O so closing and restarting the desktop
        # cannot reset the hourly limit. The transaction ends before lookup.
        with mutex, Session.begin() as db:
            if paused.is_set() or stop.is_set() or search_lock.locked():
                return None
            # A source switch can change while earlier jobs are downloading.
            # Leave unstarted jobs pending for the next pass with fresh settings.
            prefs = latest(db, PREF)
            if any(config[k] != prefs.get(k, True) for k in SWITCHES):
                return None
            window = next(
                iter(db.scalars(select(Record).where(Record.kind == "description_window"))), None
            )
            times = recent_checks(db)
            # Recheck at reservation time so lowering the limit also stops
            # unstarted items in a batch already selected by the worker.
            if len(times) >= prefs.get("limit", HOURLY):
                return None
            reserved_at = time.time()
            body = {"times": [*times, reserved_at]}
            if window:
                window.body = body
            else:
                add(db, "description_window", body)
        active.add(snapshot[0])
        try:
            job = snapshot[2]
            try:
                trace = []
                failure = None
                donor, reason, options = public_sources.lookup(pages, job, config, trace)
                duplicates = copies[snapshot[0]]
                if donor and peers[group_key(job), enrichment.place(job)] > 1:
                    # A title alone is insufficient. Only reuse an employer-
                    # confirmed requisition across the whole matching group.
                    ref = enrichment.reference(job)
                    verified = (
                        duplicates
                        and len(duplicates) + 1 == peers[group_key(job), enrichment.place(job)]
                        and ref
                        and ref
                        in (
                            enrichment.reference(donor),
                            enrichment.key(donor.get("requisition", "")),
                        )
                    )
                    if not verified:
                        if not options and donor.get("locations"):
                            options = [donor]
                        donor, reason = (
                            None,
                            "Several saved listings could match the same employer posting.",
                        )
            except Interrupted:
                return None
            except (
                httpx.HTTPError,
                ValueError,
                ParseError,
                KeyError,
                TypeError,
                AttributeError,
                RecursionError,
                IndexError,
            ) as exc:
                failure = stats.failure(exc)
                options = []
                donor, reason = None, "Public job data was unavailable or unreadable."
            if stop.is_set() or paused.is_set():
                return None
            if failure and failure[0] == "deferred" and len(trace) == 1:
                # No method ran. Release just this reservation while preserving
                # concurrent workers' timestamps and prior hourly usage.
                with mutex, Session.begin() as db:
                    window = next(
                        iter(db.scalars(select(Record).where(Record.kind == "description_window"))),
                        None,
                    )
                    if window and reserved_at in window.body["times"]:
                        kept = list(window.body["times"])
                        kept.remove(reserved_at)
                        window.body = {"times": kept}
            # Each copy receives its own transactional stale/edit check.
            # A single network lookup reserves one slot. Source statistics
            # count each job it checked, including verified copies.
            updated = 0
            # A missing or blocked page describes only that URL. Leave its
            # siblings eligible for independent checks unless verified.
            targets = [snapshot, *copies[snapshot[0]]] if donor else [snapshot]
            for target in targets:
                updated += commit(
                    target,
                    donor,
                    reason,
                    options,
                    trace,
                    failure,
                    config["directory"].get(enrichment.role(job)[0], []),
                )
            return len(targets), updated
        finally:
            active.discard(snapshot[0])

    # At most three different hosts may be active. PublicPages serializes
    # requests to the same domain even when jobs share a cached inventory.
    if todo:
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = [r for r in pool.map(check, todo) if r is not None]
        if results:
            with mutex, Session.begin() as db:
                audit(
                    db,
                    f"Adzuna employer checks · {sum(n for n, _ in results)} checked · {sum(n for _, n in results)} enriched",
                )

    return cadence(limit)


def remember_block(host, until, reason="Source cooldown"):
    # Only fixed public origins reach this callback. Store wall-clock
    # deadlines so restarting JobForge cannot bypass a Retry-After header.
    with mutex, Session.begin() as db:
        stats.health(db, host, reason=reason, blockedAt=time.time())
        blocks = latest(db, "description_cooldowns")
        add(db, "description_cooldowns", {**blocks, host: until})


def startup_compare():
    # Revisit existing excerpts on startup even if no private refresh is due.
    # Skip disabled/paused work and use only existing local records.
    with mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if latest(db, PREF).get("paused") or paused.is_set() or search_lock.locked():
            return False
        enrichment.enrich(db, automatic=True)
        return True


def start(stop):
    with Session() as db:
        if latest(db, PREF).get("paused"):
            paused.set()
        else:
            paused.clear()
    wake.clear()

    def loop():
        # Pause interrupts pacing as well as the next request. The desktop stop
        # event also interrupts idle waits so shutdown does not wait five minutes.
        pages = PublicPages(lambda seconds: stop.wait(seconds) or paused.is_set(), remember_block)
        with Session() as db:
            for host, until in latest(db, "description_cooldowns").items():
                if until > time.time():
                    pages.blocked[host] = time.monotonic() + (until - time.time())
        compared = False
        due = time.monotonic() + 10
        while not stop.wait(1):
            if time.monotonic() < due and not wake.is_set():
                continue
            wake.clear()
            # Count processing time toward the interval. At 360/hour this
            # schedules up to 12 jobs every two minutes, without overlapping.
            started = time.monotonic()
            try:
                if not compared:
                    compared = startup_compare()
                due = started + (batch(pages, stop) or 300)
            except Exception:
                logging.getLogger(__name__).error("Employer checks interrupted. Will retry.")
                due = time.monotonic() + 300

    worker = Thread(target=loop, name="JobForge employer descriptions", daemon=True)
    worker.start()
    return worker
