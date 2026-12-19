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
        self.failed = 0
        self.outages = 0
        self.recovered = 0
        self.recovery_example = ""
        self.diagnostic = []
        self.omit = set()
        self.skip_local = self.skip_recent = False
        self.size_cap = s["AdzunaPageSize"]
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

    def fetch(self, scope, index, allocation):
        # Retry from the last committed or newly accepted position. Every attempt
        # goes through reserve(), even if the previous one returned no listings.
        base = {**scope, **scope.get("pending", {})}
        if "pending" in scope and not scope["pending"].get("empty"):
            base.pop("empty", None)
        for key in ("pending", "recent", "reserved"):
            base.pop(key, None)
        label = (
            f"{scope['term']} · {scope['place'] or 'US'} · {'today' if index != 2 else 'history'}"
        )
        adzuna = self.name == "Adzuna"
        original = base.get("page_size", self.settings["AdzunaPageSize"])
        offset = (base.get("page", 1) - 1) * original
        size = min(original, self.size_cap)
        # Only one diagnostic sequence per refresh. Intermediate pages are
        # disposable until their location and date match this exact scope.
        stages = []
        previous = None
        reductions = 0
        attempts = []
        while True:
            step = base.copy()
            pages = min(self.page_cap, allocation, self.left)
            if adzuna:
                # Choose a boundary that represents the exact same row. A page 2
                # at 50 rows resumes at page 3 at 25 rows, never page 2 at 25.
                while offset % size:
                    size -= 1
                step.update(page_size=size, page=offset // size + 1)
            omitted = self.omit.union(stages[1:])
            if stages:
                # Never compare a broader probe to a saved fingerprint or
                # advance a continuation using a different sort order.
                if omitted.intersection({"results_per_page", "where", "max_days_old"}):
                    step.pop("fingerprints", None)
                if stages[0] == "keyword":
                    step["page"] = 1
            if self.last_call is not None:
                delay = 2 ** (len(attempts) - 1) if attempts and not stages else 0
                # Backoff starts after a failed response, even for a slow 504.
                time.sleep(max(delay, self.interval - (time.monotonic() - self.last_call)))
            if date.today() != self.day:
                self.stopped = True
                self.errors.append("Day changed. Refresh to use the new daily budget.")
                return step, [], False
            self.last_call = time.monotonic()
            error = None
            try:
                batch, _, more = private_search(
                    self.name,
                    {**self.settings, self.name + "Pages": pages, "_adzunaOmit": omitted},
                    "",
                    "",
                    plan=step,
                )
            except (SourceError, IncompleteSearch) as exc:
                error = exc
                batch, more = getattr(exc, "jobs", []), False

            reserved = step.get("reserved", 0)
            if reserved:
                self.calls += 1
                self.left -= reserved
                self.spent[index] += reserved
                allocation -= reserved
            if reserved < pages:
                self.stopped = True
            amount = (
                f"{size} results/page"
                if adzuna
                else f"{reserved} page{'s' if reserved != 1 else ''}"
            )
            code = getattr(error, "code", None)
            invalid = adzuna and code in (400, 422)
            if error is not None:
                self.failed += reserved
            if stages:
                # The current stage is the last field added. The remaining
                # fields stay out of the request until this stage succeeds.
                stage = stages[0]
                detail = f"{stage} {size}" if stage == "results_per_page" else stage
                self.diagnostic.append(f"{detail} · {error or 'OK'}")
                if error is None:
                    previous = step, batch, more
                    stages.pop(0)
                    if not stages:
                        self.outages = 0
                        self.size_cap = min(self.size_cap, size)
                        return previous
                    if not allocation or not self.left:
                        self.errors.append(
                            label + " · Diagnostic allocation exhausted. Position unchanged."
                        )
                        return base, [], False
                    continue
                if invalid and stage == "sort_by":
                    # The preceding response already honored both scope filters.
                    # Reuse it directly without a duplicate paid request.
                    self.omit.update(stages)
                    self.size_cap = min(self.size_cap, size)
                    self.diagnostic.append("Using last working sort options")
                    self.outages = 0
                    return previous
                if invalid and stage in ("where", "max_days_old"):
                    # Fall back through the user's own US/history queues. Never
                    # store nationwide results under a city or old jobs as new.
                    self.size_cap = min(self.size_cap, size)
                    if stage == "where":
                        self.skip_local = True
                        self.diagnostic.append("Location unavailable. Skipping local searches")
                    else:
                        self.skip_recent = True
                        self.diagnostic.append("Date filter unavailable. Using all-dates searches")
                    self.errors.append(label + f" · {stage} rejected · {error}")
                    return base, [], False
                if (
                    invalid
                    and stage == "results_per_page"
                    and size > 1
                    and reductions < 2
                    and allocation
                    and self.left
                ):
                    reductions += 1
                    size = next(n for n in (50, 25, 10, 5, 1) if n < size)
                    continue
                self.errors.append(label + f" · Diagnostic failed at {stage} · {error}")
                self.stopped = True
                return base, [], False

            if error is None:
                self.outages = 0
                if attempts:
                    self.recovered += 1
                    self.recovery_example = f"{label} · " + " → ".join([*attempts, amount + " OK"])
                return step, batch, more

            attempts.append(f"{amount} · {error}" if reserved else str(error))
            transient = getattr(error, "transient", False)
            if invalid and not self.diagnostic and allocation and self.left and not self.stopped:
                self.diagnostic.append(f"{label} · {error}")
                stages.append("keyword")
                stages.append("results_per_page")
                if scope["place"]:
                    stages.append("where")
                if index != 2:
                    stages.extend(
                        field
                        for field in ("max_days_old", "sort_by")
                        if field not in base.get("omit_sort", ())
                    )
                continue
            if transient and not adzuna:
                # Keep subsequent topics small as well during this refresh.
                self.page_cap = max(1, reserved // 4)
            if transient and len(attempts) < 3 and allocation and self.left and not self.stopped:
                continue

            # Query rejection and expired cursors are local. Credentials, usage
            # limits and unknown provider errors must never fan out across topics.
            self.errors.append(label + " · " + " → ".join(attempts))
            if transient or code in (400, 422):
                self.outages += 1
                if self.outages >= 2:
                    self.stopped = True
                    self.errors.append(
                        "Provider paused after two consecutive searches failed. Retry later."
                    )
            elif not step.get("pending", {}).get("paused"):
                self.stopped = True
            return step, batch, more

    # Debit all attempts against this stage before rotating to the next topic.
    def consume(self, index, allocation):
        queue = self.groups[index]
        while queue and allocation > 0 and self.left > 0 and not self.stopped:
            scope = queue.popleft()
            if (self.skip_local and scope["place"]) or (self.skip_recent and index != 2):
                continue
            before = self.left
            step, batch, more = self.fetch(scope, index, allocation)
            allocation -= before - self.left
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
                # Credit only the first search that returned a posting in
                # this refresh. Do not send a second request for attribution.
                job._search_term = scope["term"]
                self.jobs.setdefault(job.requisition or job.url, job)
            # Filtered federal hits still indicate a nonempty upstream page.
            empty = not batch and not step.get("returned")
            if more and empty and step.get("empty"):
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
                if more and empty:
                    scope["pending"]["empty"] = True
                if index != 2:
                    scope["pending"]["day"] = scope["day"]
            if more:
                queue.append(scope)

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
        # Report outcomes separately without refunding any uncertain charges.
        unit = "requests" if self.name == "Adzuna" else "credits"
        status += f" · {sum(self.spent) - self.failed} {unit} reserved for successful calls · {self.failed} {unit} reserved for failed calls"
        if self.diagnostic:
            status += " · Adzuna diagnostic · " + " → ".join(self.diagnostic)
        if self.recovered:
            status += f" · recovered {self.recovered} · last recovery {self.recovery_example}"
        if self.name == "Adzuna":
            return f"{self.calls} requests · local past day {local} · US past day {us} · history {history} · {status}"
        fallback = " · switched to single pages after a short batch" if self.fallback else ""
        return (
            f"{self.calls} requests · {sum(self.spent)} credits reserved · "
            f"{self.returned} returned before filtering · largest response {self.largest}{fallback} · "
            f"local today {local} · US today {us} · history {history} · {status}"
        )
