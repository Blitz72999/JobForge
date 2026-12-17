# Verify record access, upgrades and structured resume data, including project descriptions
# spanning multiple lines.
from server.profile import legacy_records, structured, suggested_updates

EXPERIENCE = """Support Specialist | Fictional Clinic
Albany, NY (Remote) • October 2023 – Present
• Managed Windows.
• Improved onboarding.
Analyst | Test Org
Albany, NY • 04/2020 - Sep. 2023
- Documented requests."""
EDUCATION = """Master of Science in Computing | Test College, Graduate School
Albany, NY • December 2023
Concentration: Systems | GPA: 3.9 | Scholarship
Bachelor of Science in Engineering | Test College
Albany, NY • May 2019
Concentration: Software | GPA: 3.8"""


def test_rows():
    parsed = structured(EXPERIENCE, EDUCATION)
    a, b = parsed["roles"]
    assert (a.start, a.end, a.location) == ("2023-10", "Present", "Albany, NY (Remote)")
    assert (b.start, b.end) == ("2020-04", "2023-09")
    assert len(a.description.splitlines()) == 2 and b.description == "- Documented requests."
    x, y = parsed["schools"]
    assert (x.school, x.degree, x.major, x.end) == (
        "Test College, Graduate School",
        "Master of Science",
        "Computing",
        "2023-12",
    )
    assert x.concentration == "Systems" and not x.start
    assert y.location == "Albany, NY" and y.end == "2019-05" and y.concentration == "Software"


def test_upgrade():
    p = dict(experience=EXPERIENCE, education=EDUCATION)
    assert set(suggested_updates(p)) == {"roles", "schools"}
    old = legacy_records(EXPERIENCE, EDUCATION)
    p.update(
        roles=[r.model_dump() for r in old["roles"]],
        schools=[r.model_dump(exclude={"location", "concentration"}) for r in old["schools"]],
    )
    assert len(suggested_updates(p)["schools"]) == 2 and len(p["schools"]) == 4
    p["roles"][0]["location"] = "Edited"
    assert "roles" not in suggested_updates(p)
    assert not suggested_updates(dict(p, autofillVersion=2, roles=[]))


def test_inline():
    r = structured(
        "Support | Org | Remote | 2020-03 - 2022-01", "College | BS | Computing | 2014 – 2018"
    )
    assert r["roles"][0].start == "2020-03"
    assert r["schools"][0].major == "Computing" and r["schools"][0].end == "2018"

    job = structured("Manager | Company | 2021 - 2022 | Dallas, TX", "")["roles"][0]
    assert (job.location, job.start, job.end) == ("Dallas, TX", "2021", "2022")


def test_projects_preserve_wrapped_descriptions():
    from server.materials import project_blocks

    first = "Automation\nReduced the time required for\nreport preparation.\nSkills Used: SQL."
    second = "Network rollout\nConfigured switches.\nSkills Used: VLANs."
    assert project_blocks(first + "\n" + second) == [first, second]
    assert project_blocks("Service desk\nSolved tickets.\n\nMonitoring") == [
        "Service desk\nSolved tickets.",
        "Monitoring",
    ]
