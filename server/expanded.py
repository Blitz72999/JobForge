# Distributes one provider's allowance over multiple specialties and locations. Each
# combination resumes independently through aggregators.query_plan.
"""Multi-query discovery using each provider’s own ledger and saved search positions."""

import time
from collections import deque
from datetime import date, timedelta

from .aggregators import (
    SourceError,
    available,
    counts,
    private_search,
    query_plan,
    save_progress,
    trial_usage,
    week_usage,
)
from .db import Session
from .feeds import IncompleteSearch
from .jobs import STATE_NAMES


# Compare configured limits with recorded usage. The search screen and the worker use this
# calculation to agree on remaining capacity.
def budget(db, s, name="JSearch"):
    today = date.today()
    history = counts(db, name)
    used = history.get(today.isoformat(), 0)
    total = sum(history.values())
    cap = s[name + "Period"]
    daily = s[name + "Daily"]
    # For every future rolling window, account for past reservations still
    # inside that window. Find the largest sustainable daily allowance.
    pace = daily
    past = total - used
    for days in range(1, 32):
        pace = min(pace, (cap - past) // days)
        past -= history.get((today - timedelta(days=31 - days)).isoformat(), 0)
    if not s[name + "Expanded"]:
        pace = daily
    pace = max(1 if daily and cap > total - used else 0, pace)
    extra = {}
    if name == "Adzuna":
        week = week_usage(history)
        extra["week"] = week
        pace = min(pace, max(0, s["AdzunaWeek"] - week + used)) if s["AdzunaMinute"] else 0
        if s["AdzunaPlan"] == "Free":
            total = max(total, trial_usage(db))
            pace = min(daily, max(0, cap - total + used))
    return dict(
        **extra,
        today=used,
        period=total,
        allowance=pace,
        remaining=max(0, min(pace - used, cap - total)),
        periodRemaining=max(0, cap - total),
        projected=min(cap, pace * 31),
    )


def terms(s, keyword, name="JSearch"):
    if keyword.strip():
        return [keyword.strip()]
    unique = {}
    for term in [s["apiQuery"], *s[name + "Topics"].splitlines()]:
        if term.strip():
            unique.setdefault(term.strip().casefold(), term.strip())
    return list(unique.values())


def areas(s, location, nationwide):
    if nationwide:
        return [""]
    if location.strip():
        return [location.strip()]
    if s["homeState"]:
        return [STATE_NAMES[s["homeState"]], ""]
    return [s["apiLocation"]]


def hint(s, keyword, location, nationwide, name="JSearch"):
    count = len(terms(s, keyword, name))
    places = " and ".join(place or "United States" for place in areas(s, location, nationwide))
    pages = s["JSearchBatchPages"]
    size = (
        f"up to {pages} {'page' if pages == 1 else 'pages'} per request · up to {10 * pages} postings"
        if name == "JSearch"
        else f"{s['AdzunaPageSize']} results requested per page"
    )
    return f"{places} · {count} search term{'s' if count != 1 else ''} · {size}"


# Queue recent local results, recent nationwide results and history separately. Rotating the
# first specialty keeps a small daily budget from always favoring one term.
class ExpandedSearch:
    def __init__(self, s, keyword, location, nationwide, restart, name="JSearch"):
        self.name = name
        self.settings = {**s, "singleApiRequest": True, name + "RecentFirst": True}
        self.interval = 0.21 if name == "JSearch" else 60 / max(1, s["AdzunaMinute"]) + 0.02
        self.day = date.today()
        with Session() as db:
            self.left = budget(db, s, name)["remaining"]
        self.calls = 0
        self.page_cap = s["JSearchBatchPages"] if name == "JSearch" else 1
        self.returned = 0
        self.largest = 0
        self.fallback = False
        self.spent = [0, 0, 0]
        self.jobs = {}
        self.errors = []
        self.last_call = None
        self.stopped = False
        self.groups = [deque(), deque(), deque()]
        self.plans = []
        self.parents = {}
        # Rotate the starting specialty daily so limited budgets also reach later terms.
        queries = terms(s, keyword, name)
        offset = self.day.toordinal() % len(queries)
        places = areas(s, location, nationwide)
        for term in queries[offset:] + queries[:offset]:
            for place in places:
                plan = query_plan(name, self.settings, term, place, not place, restart)
                self.plans.append(plan)
                self.parents[plan["recent"]["key"]] = plan
                if available(plan["recent"]):
                    self.groups[0 if place else 1].append(plan["recent"])
                if available(plan):
                    self.groups[2].append(plan)

    def save(self, db):
        for plan in self.plans:
            save_progress(db, plan)

    def run(self):
        if not self.left:
            return []
        # Local today, US today, history. Unused allocations move forward,
        # then back to still-active daily searches when history runs out.
        initial = self.left
        recent = initial // 2
        local = initial // 6 if self.groups[1] else recent
        if self.name == "Adzuna":
            # Even a small request allowance should check recent postings first.
            recent, local = max(1, recent), max(1, local)
        self.consume(0, local)
        self.consume(1, recent - self.spent[0])
        self.consume(2, self.left)
        self.consume(0, self.left)
        self.consume(1, self.left)
        return list(self.jobs.values())

    # Work through the queue within an allocation, charging reserved units and collecting
    # unique jobs for the caller to ingest.
    def consume(self, index, allocation):
        queue = self.groups[index]
        while queue and allocation > 0 and self.left > 0 and not self.stopped:
            scope = queue.popleft()
            pages = min(self.page_cap, allocation, self.left)
            step = {**scope, **scope.get("pending", {})}
            if "pending" in scope and not scope["pending"].get("empty"):
                step.pop("empty", None)
            for key in ("pending", "recent", "reserved"):
                step.pop(key, None)
            if self.last_call is not None:
                time.sleep(max(0, self.interval - (time.monotonic() - self.last_call)))
            if date.today() != self.day:
                self.stopped = True
                self.errors.append("Day changed. Refresh to use the new daily budget.")
                return
            self.last_call = time.monotonic()
            try:
                batch, _, more = private_search(
                    self.name, {**self.settings, self.name + "Pages": pages}, "", "", plan=step
                )
            except (SourceError, IncompleteSearch) as exc:
                batch = getattr(exc, "jobs", [])
                more = False
                self.errors.append(
                    f"{scope['term']} · {scope['place'] or 'US'} · {'today' if index != 2 else 'history'} · {exc}"
                )
                # A broken cursor affects only this query. Provider errors stop the run.
                self.stopped = not step.get("pending", {}).get("paused")
            if self.name == "JSearch" and "returned" in step:
                count = step["returned"]
                self.returned += count
                self.largest = max(self.largest, count)
                # A multi-page call can deliver only one page. Keep the
                # original reservation, but spend one credit at a time on
                # the remaining cursors and topics instead of reserving
                # another 20 for each small reply. Never retry a spent page.
                if step["reserved"] > 1 and (count == 10 or (more and 0 < count < 10)):
                    self.page_cap = 1
                    self.fallback = True
            for job in batch:
                self.jobs.setdefault(job.requisition or job.url, job)
            if more and not batch and step.get("empty"):
                more = False
                step["pending"] = {"paused": True}
                self.errors.append(
                    f"{scope['term']} · {scope['place'] or 'US'} · consecutive empty batches, search paused"
                )
            if "pending" in step:
                scope["pending"] = step["pending"]
                if index != 2 and self.name == "Adzuna" and not step["pending"].get("paused"):
                    # A restart may exhaust the available calls on recent pages.
                    # Clear the old history position only once a new page succeeds.
                    parent = self.parents[scope["key"]]
                    if parent["restart"] and "pending" not in parent:
                        parent["pending"] = {}
                if more and not batch:
                    scope["pending"]["empty"] = True
                if index != 2:
                    scope["pending"]["day"] = scope["day"]
            if more:
                queue.append(scope)
            reserved = step.get("reserved", 0)
            if reserved:
                self.calls += 1
                self.left -= reserved
                self.spent[index] += reserved
                allocation -= reserved
            if reserved < pages:
                self.stopped = True

    # Explain how the allowance was divided. A request, a reserved credit and an imported
    # posting are different counts.
    def report(self):
        local, us, history = self.spent
        status = (
            "stopped"
            if self.stopped
            else "no more active searches"
            if not any(self.groups)
            else "daily budget used"
        )
        if self.name == "Adzuna":
            return f"{self.calls} requests · local past day {local} · US past day {us} · history {history} · {status}"
        fallback = " · switched to single pages after a short batch" if self.fallback else ""
        return (
            f"{self.calls} requests · {sum(self.spent)} credits reserved · "
            f"{self.returned} returned before filtering · largest response {self.largest}{fallback} · "
            f"local today {local} · US today {us} · history {history} · {status}"
        )
