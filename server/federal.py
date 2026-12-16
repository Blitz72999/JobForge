import re

from .jobs import overlap
from .materials import lines


def matrix(j, p):
    history = lines(p.get("experience", "") + "\n" + p.get("federal", ""))
    result = []
    for req in re.split(r"\n|(?<=\.)\s+", j["specialized"] + "\n" + j["required"]):
        if not req.strip():
            continue
        best = max(history, key=lambda x: overlap(req, x), default="")
        value = overlap(req, best)
        result.append(
            dict(
                requirement=req,
                evidence=best if value else "",
                strength="Strong overlap" if value >= 0.75 else "Partial" if value else "Missing",
                recommendation=best if value else "Add verified duties to the master resume.",
                missing="Confirm duration and grade equivalence."
                if value >= 0.75
                else "Verify scope, duration and duties.",
            )
        )
    return result
