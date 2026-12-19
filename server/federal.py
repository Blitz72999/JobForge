# Builds the federal evidence matrix displayed in JobDetails. A strong wording match still
# requires human review of duration and grade.
from . import fit
from .jobs import overlap
from .materials import lines
from .qualifications import identity, required_rows, scored_requirement
from .skills import detect


# For each scored requirement choose the strongest individual work example. This is more
# specific than the whole-profile score in jobs.py.
def matrix(j, p):
    history = lines(p.get("experience", "") + "\n" + p.get("federal", ""))
    # A competency may be supported by multiple actions from different
    # jobs. Preserve the original quotes for the reviewer.
    proof = {}
    for line in history:
        for name in fit.competencies(line, True):
            proof.setdefault(name, line)
    result = []
    for req in filter(scored_requirement, required_rows(j)):
        need = identity(req)
        best = max(history, key=lambda x: overlap(need, x), default="")
        value = overlap(need, best)
        parts = fit.competencies(req)
        hits = [proof[name] for name in parts if name in proof]
        tools = detect(req)
        # Do not upgrade a general action to strong evidence for a specific
        # product that never appears in the supporting employment text.
        if tools and not set(tools).issubset(detect(" ".join(hits))):
            hits = []
        if hits and len(hits) / len(parts) * 0.85 > value:
            best = "\n".join(dict.fromkeys(hits))
            value = 0.85 * len(hits) / len(parts)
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
