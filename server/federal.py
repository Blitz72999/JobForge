# Builds the federal evidence matrix displayed in JobDetails. A strong wording match still
# requires human review of duration and grade.
from .jobs import overlap
from .materials import lines
from .qualifications import identity, required_rows, scored_requirement


# For each scored requirement choose the strongest individual work example. This is more
# specific than the whole-profile score in jobs.py.
def matrix(j, p):
    history = lines(p.get("experience", "") + "\n" + p.get("federal", ""))
    result = []
    for req in filter(scored_requirement, required_rows(j)):
        need = identity(req)
        best = max(history, key=lambda x: overlap(need, x), default="")
        value = overlap(need, best)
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
