"""Requirements stay readable from source text through matching and matrix display."""

import pytest

from server.federal import matrix
from server.feeds import plain
from server.jobs import Job, Settings, match
from server.qualifications import requirements

MINIMUM = (
    "You may meet the minimum qualifications for the GS-13, if you possess the specialized "
    "experience, education, or a combination of the two."
)
GRADES = "For positions at the GS-12, GS-13, GS-14, or GS-15 grade levels, applicants must meet the competencies."
TEAM = "Teamwork- Encourages pride, trust, and group identity; works with others to achieve goals."
TECH = (
    "Technical Competence- Uses knowledge gained through formal training or on-the-job experience."
)


def test_existing_federal_posting():
    job = Job(
        title="IT Specialist",
        company="Agency",
        source="USAJOBS",
        grade="GS-13",
        specialized=f"{MINIMUM}\n{GRADES}\n8.\n{TEAM}\n9. {TECH}",
        required=f"{MINIMUM}\n{GRADES}\n{TEAM}\n9.\n{TECH}",
    ).model_dump()
    expected = [MINIMUM, GRADES, "8. " + TEAM, "9. " + TECH]
    profile = {"experience": "Bookkeeping"}
    assert [row["requirement"] for row in matrix(job, profile)] == expected
    missing = match(job, profile, Settings().model_dump())["missing"]
    assert missing == ["Required · " + item for item in expected]


@pytest.mark.parametrize("phrase", ["One year", "one (1) year", "52 weeks", "12 months", "1 year"])
def test_duration_score_and_no_repeated_missing(phrase):
    text = f"{phrase} of specialized experience equivalent to the GS-12 level is required."
    job = Job(
        company="Example", title="IT", sector="Federal", grade="GS-13", description=text
    ).model_dump()
    assert job["experience"] == text
    report = match(job, {"experience": "Unrelated"}, Settings().model_dump())
    assert "Experience" in report["scores"]
    assert len([s for s in report["missing"] if text in s]) == 1


def test_inline_markup_and_independent_skills():
    text = (
        "Required experience with Linux, DNS, or Active Directory; familiarity with U.S. networks."
    )
    html = "<p>Required experience with <b>Linux</b>, DNS, or Active Directory; familiarity with U.S. networks.</p>"
    job = Job(title="IT", company="Example", sector="Private", description=plain(html)).model_dump()
    assert job["required"] == text
    result = match(job, {"experience": "Bookkeeping"}, Settings().model_dump())
    assert [x for x in result["missing"] if x.startswith("Required")] == ["Required · " + text]
    assert {"Linux", "DNS"}.issubset(result["skillGaps"])


def test_numbering_wraps_and_bullets():
    assert requirements("8. " + TEAM + " 9. " + TECH) == ["8. " + TEAM, "9. " + TECH]
    assert requirements(
        "8.\nTeamwork-\nEncourages pride,\ntrust, and group identity; works with others to achieve goals.\n9."
    ) == ["8. " + TEAM]
    assert requirements("Required 3.5 years in the U.S. working with Linux.\n• DNS\n• TCP/IP") == [
        "Required 3.5 years in the U.S. working with Linux.",
        "DNS",
        "TCP/IP",
    ]
    assert requirements(MINIMUM.replace(", ", ",\n")) == [MINIMUM]


def test_number_is_not_evidence():
    row = matrix(
        {"specialized": "9. Maintained DNS servers"}, {"experience": "Maintained DNS servers"}
    )[0]
    assert row["strength"] == "Strong overlap"
    assert row["requirement"].startswith("9.")
