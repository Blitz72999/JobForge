# Supplies fixture records only when explicitly running the demo. The desktop launcher clears
# demo mode before loading the app.
"""Fictional fixture for the isolated, opt-in preview database only."""

from datetime import datetime, timedelta

from .db import add, audit, latest
from .jobs import Job
from .profile import Profile
from .workflow import Options, generate


# Populate the preview workspace with example data for the screens that normally depend on
# imports.
def seed(db):
    if latest(db, "demo"):
        return
    add(db, "demo", {"seeded": True})
    add(
        db,
        "profile",
        Profile(
            name="Alex Morgan",
            email="alex@example.com",
            location="Peekskill, NY",
            verified=True,
            summary="IT support specialist focused on endpoint management, identity and network operations.",
            experience="Example Systems · IT Support Specialist · 2022–present\n- Managed Windows Server and Active Directory for 120 users.\n- Automated endpoint checks with PowerShell and Microsoft Intune.\n- Investigated network incidents and documented fixes in ServiceNow.",
            skills="Windows, Windows Server, Active Directory, Azure, PowerShell, DNS, Microsoft 365, Intune, Linux, Networking, ServiceNow, TCP/IP, Python, SIEM, Splunk, Troubleshooting, AWS",
            education="BS Information Technology",
            projects="Automated DNS health checks with Python.",
            certifications="CompTIA Security+",
        ).model_dump(),
    )
    top = [
        ("Microsoft", "Systems Administrator", "New York, NY", "Hybrid", "$95k – $130k"),
        ("Google", "IT Support Engineer", "United States", "Remote", "$88k – $122k"),
        ("Amazon", "Cloud Support Engineer", "New York, NY", "Hybrid", "$92k – $128k"),
        ("Spotify", "IT Operations Analyst", "New York, NY", "On-site", "$84k – $110k"),
        (
            "Department of Veterans Affairs",
            "IT Specialist",
            "United States",
            "Remote",
            "$78k – $102k",
        ),
    ]
    companies = [
        "Stripe",
        "Datadog",
        "IBM",
        "Cisco",
        "Adobe",
        "Salesforce",
        "Oracle",
        "Deloitte",
        "Netflix",
        "Cloudflare",
        "Atlassian",
        "Slack",
        "Dropbox",
        "Meta",
        "Capital One",
        "NVIDIA",
        "HubSpot",
        "Airbnb",
        "Notion",
        "PayPal",
        "Apple",
        "Zoom",
        "Shopify",
        "Okta",
        "Intel",
        "Reddit",
        "MongoDB",
        "GitHub",
    ]
    roles = [
        "SOC Analyst",
        "Network Administrator",
        "IT Operations Analyst",
        "Desktop Support Engineer",
        "IT Administrator",
        "Security Analyst",
        "IT Automation Engineer",
        "Systems Analyst",
    ]
    federal_roles = [
        ("Department of Energy", "IT Specialist (Systems Administration)", "2210", "GS-11 – GS-13"),
        ("Department of Commerce", "Computer Scientist", "1550", "GS-13"),
        ("Department of the Interior", "Network Administrator", "2210", "GS-12"),
        ("Department of Transportation", "IT Support Specialist", "0335", "GS-7"),
        ("Department of Veterans Affairs", "Cybersecurity Analyst", "2210", "GS-9 – GS-11"),
        ("Department of Agriculture", "Security Engineer", "2210", "GS-14"),
    ]
    today = datetime.now().astimezone()

    def stamp(d):
        return (today - timedelta(days=d)).isoformat()

    applied = [4, 2, 3, 5, 3, 4, 6, 3, 5, 4, 7, 5, 6, 8]
    stages = (
        ["Offer"] * 2
        + ["Assessment"] * 4
        + ["Applied"] * 26
        + ["Rejected"] * 10
        + ["Withdrawn"] * 10
    )
    index = 0
    for day, n in enumerate([7, 10, 8, 14, 11, 16, 12, 9, 15, 12, 19, 14, 18, 23]):
        for i in range(n):
            age = 13 - day
            sent = i < applied[day]
            if sent:
                interview_count = [0, 1, 0, 1, 1, 0, 1, 0, 1, 2, 0, 1, 1, 2][day]
                status = (
                    "Interviewing"
                    if i < interview_count
                    else stages.pop(0)
                    if stages
                    else "Applied"
                )
            else:
                status = (
                    "Ready for review"
                    if index in [6, 15]
                    else "Shortlisted"
                    if i == n - 1
                    else "Discovered"
                )
            special = age == 0 and n - i <= 5
            z = n - i - 1
            if special:
                company, title, loc, mode, pay = top[z]
            else:
                company, title, loc, mode, pay = (
                    companies[index % 28],
                    roles[index // 28],
                    "New York, NY",
                    "Hybrid",
                    "$74k – $98k",
                )
            if (
                not sent
                and not special
                and i - applied[day] < [1, 2, 1, 3, 2, 4, 3, 1, 2, 3, 2, 4, 3, 1][day]
            ):
                match_extra = True
            else:
                match_extra = False
            grade, series = "GS-11", "2210"
            employment = "Full-time"
            if not special and not sent and index not in (6, 15):
                if i in (applied[day], applied[day] + 1):
                    role = (day * 2 + i - applied[day]) % len(federal_roles)
                    company, title, series, grade = federal_roles[role]
                    pay = [
                        "$89k – $135k",
                        "$105k – $138k",
                        "$96k – $124k",
                        "$53k – $72k",
                        "$72k – $111k",
                        "$132k – $166k",
                    ][role]
                    loc = ["Washington, DC", "New York, NY", "Arlington, VA", "Albany, NY"][day % 4]
                    if index % 5 == 0:
                        employment = "Part-time"
                else:
                    if index % 4 == 0:
                        title = [
                            "Security Architect",
                            "Penetration Tester",
                            "Incident Response Analyst",
                        ][index % 3]
                    loc = [
                        "New York, NY",
                        "White Plains, NY",
                        "Peekskill, NY",
                        "Boston, MA",
                        "Jersey City, NJ",
                    ][index % 5]
                    employment = ["Full-time", "Contract", "Internship", "Part-time"][index % 4]
            fed = company.startswith("Department")
            skills = (
                [
                    "Windows Server, Active Directory, PowerShell, Azure, DNS, Intune, Linux, VMware",
                    "Microsoft 365, ServiceNow, Troubleshooting, Networking, Linux, Azure, DNS, Windows, TCP/IP, Jamf",
                    "AWS, Linux, DNS, Python, TCP/IP, Docker, Terraform",
                    "Networking, ServiceNow, PowerShell, Intune, Okta, ITIL",
                    "Windows, DNS, Azure, ITIL",
                ][z]
                if special
                else "Windows, Azure, ServiceNow, VMware, ITIL, Okta"
            )
            if match_extra:
                skills = "Windows, Azure, Networking, ITIL"
            req = (
                "Active Directory"
                if special and z == 0
                else "Networking"
                if special or match_extra
                else "Windows, ITIL"
            )
            j = Job(
                title=title,
                company=company,
                location=loc,
                mode=mode,
                salary=pay,
                employment=employment,
                level=""
                if fed
                else "Entry level / new grad"
                if employment == "Internship"
                else ["Entry level / new grad", "Junior", "Mid-level", "Senior", "Expert"][
                    (index // 3) % 5
                ],
                schedule=employment,
                appointment=("Temporary" if index % 4 == 0 else "Permanent") if fed else "",
                travel=["0%", "10%", "25%", "50%"][index % 4] if fed else "",
                relocation=("Authorized" if index % 3 else "Not authorized") if fed else "",
                telework=["Eligible", "Not eligible", "N/A"][index % 3] if fed else "",
                deadline=(today + timedelta(days=30 - age)).date().isoformat() if fed else "",
                source="USAJOBS" if fed else "Sample",
                requisition=f"DEMO-{index}",
                posted=stamp(age)[:10],
                required=req,
                preferred="Linux" if special and z != 1 else "Jamf",
                education="Information Technology",
                skills=skills,
                description=f"Support the {company} technology team as a {title}. Maintain reliable systems, investigate incidents and improve documentation for end users.\nTechnical environment includes {skills}.",
                series=series if fed else "",
                grade=grade if fed else "",
                specialized="Managed Windows Server and Active Directory." if fed else "",
            ).model_dump()
            r = add(
                db,
                "job",
                dict(
                    j,
                    status=status,
                    saved=status == "Shortlisted",
                    history=[dict(status=status, stamp=stamp(age))],
                    applied=stamp(age)[:10] if sent else "",
                    followup="",
                    notes="",
                    drafts={},
                    answers=[],
                ),
                stamp=stamp(age),
            )
            if status == "Ready for review":
                for kind in ["Resume", "Cover letter"]:
                    generate(db, r, Options(kind=kind))
            index += 1
    audit(db, "Sample workspace created")
