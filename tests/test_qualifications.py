# Exercise qualification splitting, duplicate suppression and duration scoring on
# representative job descriptions.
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


def test_separate_evidence_from_instructions_and_verification():
    profile = {"skills": "Linux"}
    settings = Settings().model_dump()
    job = Job(title="IT Specialist", company="Agency", skills="Linux").model_dump()
    base = match(job, profile, settings)
    benefits = "You may be eligible for discretionary bonuses."
    clearance = "Must be eligible for a security clearance."
    job.update(
        required="What We’re Looking for (Minimum Qualifications)\nYou will receive credit for all qualifying experience, including volunteer experience.\n#LI-123\n"
        + benefits,
        eligibility=benefits + "\n" + clearance,
        clearance=clearance,
    )
    report = match(job, profile, settings)
    assert report["scores"] == base["scores"] and report["score"] == base["score"]
    assert report["flags"] == ["Confirm clearance · " + clearance]
    assert not matrix(job, profile)
    true_rule = "You must have U.S. citizenship and may be eligible for benefits."
    job.update(required=true_rule, eligibility=true_rule)
    assert matrix(job, profile)[0]["requirement"] == true_rule
    assert "Confirm eligibility · " + true_rule in match(job, profile, settings)["flags"]


def test_verified_network_skills_cover_general_terms_only():
    profile = {"skills": "OpenVPN, VLANs, Firewall policies, Jira"}
    job = Job(
        title="Network Engineer",
        company="Example",
        skills="VPN, VLAN, Firewall, Jira, Help Desk, Customer Service",
    ).model_dump()
    result = match(job, profile, Settings().model_dump())
    assert result["skillGaps"] == ["Help Desk", "Customer Service"]
    assert result["scores"]["Skills"] == 67
    job.update(skills="OpenVPN")
    assert match(job, {"skills": "VPN"}, Settings().model_dump())["skillGaps"] == ["OpenVPN"]
