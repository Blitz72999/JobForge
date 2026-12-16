"""Multi-query JSearch discovery using the same credit ledger and cursors as regular searches."""

import time
from collections import deque
from datetime import date, timedelta

from .aggregators import SourceError, available, counts, private_search, query_plan, save_progress
from .db import Session
from .feeds import IncompleteSearch
from .jobs import STATE_NAMES


def budget(db, s):
    today = date.today()
    history = counts(db, "JSearch")
    used = history.get(today.isoformat(), 0)
    total = sum(history.values())
    cap = s["JSearchPeriod"]
    daily = s["JSearchDaily"]
    # For every future rolling window, account for past reservations still
    # inside that window. Find the largest sustainable daily allowance.
    pace = daily
    past = total - used
    for days in range(1, 32):
        pace = min(pace, (cap - past) // days)
        past -= history.get((today - timedelta(days=31 - days)).isoformat(), 0)
    if not s["JSearchExpanded"]:
        pace = daily
    pace = max(1 if daily and cap > total - used else 0, pace)
    return dict(
        today=used,
        period=total,
        allowance=pace,
        remaining=max(0, min(pace - used, cap - total)),
        periodRemaining=max(0, cap - total),
        projected=min(cap, pace * 31),
    )


def terms(s, keyword):
    if keyword.strip():
        return [keyword.strip()]
    unique = {}
    for term in [s["apiQuery"], *s["JSearchTopics"].splitlines()]:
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


def hint(s, keyword, location, nationwide):
    count = len(terms(s, keyword))
    places = " and ".join(place or "United States" for place in areas(s, location, nationwide))
    return f"{places} · {count} search term{'s' if count != 1 else ''} · up to 20 pages per request"


class ExpandedSearch:
    def __init__(self, s, keyword, location, nationwide, restart):
        self.settings = {**s, "singleApiRequest": True, "JSearchRecentFirst": True}
        self.day = date.today()
        with Session() as db:
            self.left = budget(db, s)["remaining"]
        self.calls = 0
        self.spent = [0, 0, 0]
        self.jobs = {}
        self.errors = []
        self.last_call = None
        self.stopped = False
        self.groups = [deque(), deque(), deque()]
        self.plans = []
        # Rotate the starting specialty daily so limited budgets also reach later terms.
        queries = terms(s, keyword)
        offset = self.day.toordinal() % len(queries)
        places = areas(s, location, nationwide)
        for term in queries[offset:] + queries[:offset]:
            for place in places:
                plan = query_plan("JSearch", self.settings, term, place, not place, restart)
                self.plans.append(plan)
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
        local = initial // 6 if self.groups[1] else initial // 2
        self.consume(0, local)
        self.consume(1, initial // 2 - self.spent[0])
        self.consume(2, self.left)
        self.consume(0, self.left)
        self.consume(1, self.left)
        return list(self.jobs.values())

    def consume(self, index, allocation):
        queue = self.groups[index]
        while queue and allocation > 0 and self.left > 0 and not self.stopped:
            scope = queue.popleft()
            pages = min(20, allocation, self.left)
            step = {**scope, **scope.get("pending", {})}
            if "pending" in scope and not scope["pending"].get("empty"):
                step.pop("empty", None)
            for key in ("pending", "recent", "reserved"):
                step.pop(key, None)
            if self.last_call is not None:
                time.sleep(max(0, 0.21 - (time.monotonic() - self.last_call)))
            if date.today() != self.day:
                self.stopped = True
                self.errors.append("Day changed. Refresh to use the new daily budget.")
                return
            self.last_call = time.monotonic()
            try:
                batch, _, more = private_search(
                    "JSearch", {**self.settings, "JSearchPages": pages}, "", "", plan=step
                )
            except (SourceError, IncompleteSearch) as exc:
                batch = getattr(exc, "jobs", [])
                more = False
                self.errors.append(
                    f"{scope['term']} · {scope['place'] or 'US'} · {'today' if index != 2 else 'history'} · {exc}"
                )
                # A broken cursor affects only this query. Provider errors stop the run.
                self.stopped = not step.get("pending", {}).get("paused")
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

    def report(self):
        local, us, history = self.spent
        status = (
            "stopped"
            if self.stopped
            else "no more active searches"
            if not any(self.groups)
            else "daily budget used"
        )
        return (
            f"{self.calls} requests · {sum(self.spent)} credits reserved · "
            f"local today {local} · US today {us} · history {history} · {status}"
        )
