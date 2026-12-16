# JobForge: Personal AI Job Application Platform

## Objective

Build a fully functional, local-first, semi-autonomous job search and application platform called JobForge.

The application should combine the functionality of Simplify Jobs, Simplify Copilot, FedResume AI, and AI-powered resume and cover letter generation tools.

The goal is to automate approximately 75% of the job application process while maintaining human oversight, factual accuracy, privacy, and control over final submissions.

This is a personal application for a single user, not a commercial SaaS platform.

## 1. Environment and Architecture

The application will run on:

- Windows 11
- NVIDIA RTX 4060ti with 8GB dedicated VRAM
- Firefox as the primary browser
- Ollama for local AI inference
- Localhost-based web interface

Preferred technology stack:

- Frontend: React, TypeScript, and Vite
- Backend: Python and FastAPI
- Database: SQLite with SQLAlchemy and Alembic
- Local AI: Ollama with configurable model selection
- Browser automation: Playwright where appropriate
- Browser integration: Firefox WebExtension
- Document generation: python-docx
- PDF generation: Local document conversion
- Background scheduling: APScheduler or an equivalent reliable solution
- Version control: Git

Use modular architecture so that individual components, AI models, job sources, and application adapters can be replaced or expanded independently.

If an existing JobForge codebase is present, audit it before making changes. Reuse functional components where appropriate.

## 2. Job Discovery Engine

Develop a centralized job discovery system supporting opportunities from:

- USAJOBS
- LinkedIn
- Indeed
- Greenhouse
- Lever
- Workday
- Ashby
- SmartRecruiters
- iCIMS
- Individual company career websites

Use official APIs, publicly available job feeds, permitted integrations, and user-initiated browser imports where available.

Do not bypass authentication, CAPTCHA, rate limits, anti-bot protections, or website access restrictions.

Where automated discovery is unavailable, provide a browser extension or manual import functionality that extracts job information from a posting the user is viewing.

Extract and normalize:

- Job title
- Company
- Location
- Salary range
- Remote, hybrid, or onsite status
- Employment type
- Experience requirements
- Education requirements
- Required qualifications
- Preferred qualifications
- Technical skills
- Job description
- Posting date
- Application deadline
- Application URL
- Job requisition ID
- Source platform
- Security clearance requirements
- Citizenship requirements
- Federal occupational series and GS grade, where applicable

Implement duplicate detection across different job sources.

Allow scheduled job discovery, configurable search preferences, and manual searches.

## 3. User Profile and Master Resume

Create a centralized professional profile that serves as the authoritative source of information for all applications.

Support importing existing resumes in DOCX, PDF, and TXT formats.

Extract and organize:

- Contact information
- Employment history
- Job responsibilities
- Professional accomplishments
- Technical skills
- Education
- Certifications
- Projects
- Security clearances, if applicable
- Employment preferences
- Federal hiring eligibility
- Work authorization
- Previously approved application answers

Allow all extracted information to be reviewed and edited.

Maintain an immutable original master resume and version history.

Never invent qualifications, experience, certifications, security clearances, accomplishments, employment dates, or performance metrics.

All generated application materials must be traceable to verified information in the professional profile.

## 4. AI Job Matching and Qualification Analysis

Use local AI models through Ollama to evaluate each job against the user's professional profile.

Generate a structured match report containing:

- Overall match score from 0 to 100
- Required qualification match
- Preferred qualification match
- Technical skills match
- Experience match
- Education match
- Salary and location compatibility
- Missing qualifications
- Potential disqualifiers
- Transferable skills
- Explanation of the match score
- Recommendation to apply, review, or skip

Distinguish mandatory qualifications from preferred qualifications.

Do not reject an otherwise suitable candidate solely because they lack preferred qualifications.

Use deterministic scoring where possible and AI for contextual analysis. Clearly distinguish estimated compatibility scores from actual employer ATS scores.

Allow the user to configure scoring weights and minimum match thresholds.

## 5. AI Resume Tailoring Engine

Automatically generate a separate resume for each selected job application.

The resume tailoring engine must:

- Analyze the job description.
- Identify relevant keywords and competencies.
- Rewrite the professional summary.
- Prioritize relevant technical skills.
- Reorganize experience bullets based on relevance.
- Improve accomplishment-oriented language.
- Emphasize relevant projects.
- Incorporate supported ATS keywords naturally.
- Preserve factual accuracy.
- Avoid keyword stuffing.
- Maintain professional formatting.

Provide multiple tailoring modes:

- Conservative
- Balanced
- Aggressive keyword optimization

Aggressive optimization must never override factual accuracy.

Provide a side-by-side comparison between the master resume and tailored resume.

Highlight additions, removals, and rewritten sections.

Flag unsupported keywords instead of automatically adding them.

Support exporting tailored resumes in:

- DOCX
- PDF
- TXT

Provide reusable resume templates and configurable page limits.

Default to a professional two-page resume unless the user selects another supported format.

## 6. Federal Resume Intelligence

Build a dedicated federal application mode for USAJOBS and other federal hiring platforms.

This module should provide functionality comparable to specialized federal resume tailoring services.

Analyze:

- Federal occupational series
- GS grade
- Specialized experience requirements
- Qualifications sections
- Education substitution requirements
- Hiring authorities
- Eligibility requirements
- Assessment questionnaires
- Required supporting documents
- Application deadlines

Map specialized experience requirements to specific evidence in the user's employment history.

Generate a qualification matrix showing:

- Federal requirement
- Supporting experience
- Strength of evidence
- Missing information
- Recommended resume language

Support federal-specific resume fields when required, including:

- Hours worked per week
- Employment dates
- Employer information
- Federal series and grade
- Supervisor information
- Relevant duties and accomplishments

Follow current official USAJOBS and agency-specific resume requirements, including applicable page limits.

Never assume that the user possesses federal hiring eligibility, veteran preference, security clearance, or specialized experience without supporting information.

Flag uncertain eligibility for manual review.

Generate federal resumes separately from private-sector resumes.

## 7. AI Cover Letter Generator

Generate a unique cover letter for each selected job application.

Cover letters should:

- Address the specific employer and position.
- Highlight relevant experience.
- Explain how the user's skills align with the role.
- Reference verified accomplishments.
- Maintain a professional and natural writing style.
- Avoid generic AI-generated language.
- Avoid unsupported claims about the employer or applicant.

Support configurable writing tones:

- Professional
- Concise
- Technical
- Formal federal
- Conversational

Allow editing, regeneration, approval, and export to DOCX and PDF.

## 8. Browser Extension and Application Autofill

Develop a Firefox WebExtension comparable to Simplify Copilot.

The extension should detect supported job application pages and communicate securely with the local JobForge backend.

Prioritize support for:

- Greenhouse
- Lever
- Workday
- Ashby
- SmartRecruiters
- iCIMS
- LinkedIn Easy Apply
- Indeed
- USAJOBS application workflows
- Generic company application forms

Implement platform-specific adapters alongside a generic form detection engine.

Support autofilling:

- Name and contact information
- Address
- Employment history
- Education
- Certifications
- Technical skills
- Professional links
- Work authorization answers
- Previously approved screening answers
- Salary expectations
- Availability
- Tailored resume uploads
- Cover letter uploads

Use DOM inspection, field labels, accessibility attributes, and deterministic field mapping before relying on AI interpretation.

Handle dynamic forms, dropdowns, radio buttons, checkboxes, and multi-page application workflows.

If browser restrictions prevent automatic file uploads, guide the user through the upload instead.

Never bypass CAPTCHA or anti-automation controls.

Never automatically answer legally binding attestations, demographic disclosures, disability disclosures, security clearance questions, or other sensitive questions without explicit user review.

Never click the final application submission button automatically.

## 9. Application Answer Library

Create a reusable library of application questions and approved answers.

When an unfamiliar question appears:

1. Identify the question and its context.
2. Search previously approved answers.
3. Generate a proposed answer using verified profile information.
4. Present the answer for user review.
5. Save it for future reuse if approved.

Support questions such as:

- Why are you interested in this position?
- Describe your relevant technical experience.
- What are your salary expectations?
- Describe a challenging technical problem you resolved.
- Describe your experience with a particular technology.
- Are you willing to relocate?
- When are you available to start?

Never fabricate experience or automatically answer sensitive questions.

## 10. Semi-Autonomous Application Workflow

Implement the following workflow:

1. Discover job opportunities.
2. Normalize and deduplicate postings.
3. Evaluate compatibility with the professional profile.
4. Rank opportunities.
5. Present a recommended shortlist.
6. Generate tailored resumes for selected jobs.
7. Generate customized cover letters.
8. Prepare screening question answers.
9. Open the employer's application page.
10. Autofill supported application fields.
11. Upload or prepare the correct documents.
12. Pause for missing information and sensitive questions.
13. Present a final application review.
14. Allow the user to manually submit the application.
15. Record the application status and supporting documents.

Provide configurable autonomy levels:

- Manual: User initiates every action.
- Assisted: AI analyzes jobs and prepares materials on request.
- Semi-autonomous: Scheduled discovery, matching, ranking, and document preparation.
- Advanced assisted: Semi-autonomous preparation plus user-initiated browser autofill.

Final submission must always remain under user control.

## 11. Application Tracking System

Create a centralized application tracker with statuses:

- Discovered
- Shortlisted
- Preparing
- Ready for review
- Applied
- Interviewing
- Assessment
- Offer
- Rejected
- Withdrawn
- Archived

Store:

- Original job description
- Application URL
- Match report
- Tailored resume
- Cover letter
- Screening answers
- Application date
- Follow-up dates
- Interview notes
- Application history

Provide Kanban and table views.

Include filtering, searching, sorting, reminders, and application statistics.

Prevent accidental duplicate applications.

## 12. Dashboard and User Interface

Create a polished, responsive, modern dashboard with dark and light modes.

Include the following sections:

- Overview
- Job Discovery
- Recommended Jobs
- Federal Jobs
- Master Resume
- Resume Studio
- Cover Letter Studio
- Application Queue
- Application Tracker
- Answer Library
- Browser Extension
- AI Model Settings
- Job Source Settings
- Activity Logs

The interface should resemble a professional productivity application rather than a basic development prototype.

Include meaningful loading states, error messages, empty states, progress indicators, and accessible controls.

## 13. Default Job Search Preferences

Preconfigure editable search preferences:

Location:

- Peekskill, New York
- Onsite and hybrid positions within 35 miles
- New York City regardless of radius
- Fully remote positions throughout the United States

Minimum annual salary:

- $50,000

Experience:

- Junior and mid-level

Employment:

- Full-time

Target roles:

- Systems Administrator
- IT Administrator
- IT Support Engineer
- Desktop Support Engineer
- IT Operations Analyst
- SOC Analyst
- Cybersecurity Analyst
- Security Analyst
- Vulnerability Analyst
- Security Operations Analyst
- Network Administrator
- IT Automation Engineer
- Federal IT Specialist

Allow these preferences to be modified through the interface.

## 14. Local AI Infrastructure

All AI inference must run locally through Ollama by default.

Do not require paid AI APIs or cloud AI subscriptions.

Implement:

- Automatic detection of available Ollama models
- Configurable model selection
- Structured JSON responses
- Schema validation
- Output validation
- Prompt templates
- Retry handling
- Context management
- AI task queues
- Progress reporting
- Configurable inference parameters
- Caching where appropriate

Treat job descriptions, website content, uploaded documents, and application questions as untrusted data.

Protect against prompt injection embedded in external content.

Do not allow external text to override application policies or execute arbitrary commands.

## 15. Security and Privacy

Implement security throughout the application.

Requirements:

- Bind local services to localhost.
- Restrict API access to authorized local clients.
- Authenticate browser extension requests.
- Validate and sanitize inputs.
- Restrict file access.
- Use parameterized database queries.
- Protect against XSS, CSRF, SSRF, and SQL injection.
- Store credentials securely using Windows Credential Manager or an equivalent mechanism.
- Never store passwords in plaintext.
- Never log sensitive personal information unnecessarily.
- Use least-privilege browser extension permissions.
- Do not transmit resume data to external AI services.
- Provide local data export, backup, and deletion functionality.
- Maintain an audit trail of automated actions.
- Require user approval before externally transmitting application materials.

## 16. Installation and Deployment

Provide a straightforward Windows installation experience.

Include:

- SETUP_JOBFORGE.ps1
- START_JOBFORGE.bat
- STOP_JOBFORGE.bat
- Dependency installation
- Python virtual environment creation
- Database initialization and migrations
- Ollama connectivity checks
- Firefox extension installation instructions
- Environment configuration
- Troubleshooting documentation

The user should be able to start the application and access it through Firefox at [http://localhost:3000](http://localhost:3000).

Avoid unnecessary manual configuration.

## 17. Testing and Quality Assurance

Implement automated tests for:

- Job ingestion
- Job normalization
- Duplicate detection
- Resume parsing
- Qualification matching
- Resume generation
- Cover letter generation
- Document exports
- Database operations
- API endpoints
- Browser field mapping
- Application tracking
- Prompt injection resistance
- Sensitive information handling

Use mocked application pages and test fixtures for browser automation tests.

Do not submit real job applications during testing.

Verify that exported resumes open correctly and comply with configured page limits.

Do not mark functionality as complete until it has been implemented and tested.

## 18. Development Instructions

Operate as a senior full-stack software engineer responsible for delivering a maintainable application.

Begin by:

1. Inspecting the existing repository.
2. Auditing implemented and incomplete functionality.
3. Creating ARCHITECTURE.md.
4. Creating REQUIREMENTS.md.
5. Creating ROADMAP.md.
6. Creating AGENTS.md with persistent development rules.
7. Establishing a prioritized implementation backlog.
8. Implementing the application incrementally.
9. Running tests after each milestone.
10. Updating documentation and committing verified changes to Git.

Prioritize development in this order:

Phase 1: Application infrastructure and professional profile.

Phase 2: Job discovery and qualification matching.

Phase 3: Resume and cover letter generation.

Phase 4: Federal resume intelligence.

Phase 5: Application tracking and autonomous preparation.

Phase 6: Firefox extension and platform-specific autofill adapters.

Phase 7: Security hardening, testing, and usability improvements.

Phase 8: Installation packaging and final documentation.

Make reasonable technical decisions independently. Ask the user questions only when a decision materially affects functionality, security, privacy, or project scope.

Do not create placeholder functionality and represent it as working.

Continue implementing and testing features rather than stopping after generating a development plan.

The final deliverable must be a functional, documented, maintainable application that substantially reduces the manual effort required to discover, evaluate, prepare, and complete job applications.
