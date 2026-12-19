# Prioritized implementation backlog

1. Establish local storage, migrations, API security and reviewed profile versions.
2. Normalize postings, deduplicate, discover and score matches.
3. Tailor and compare documents, export locally and integrate Ollama.
4. Add federal evidence review and federal documents.
5. Track status changes, screening answers, reminders and scheduled work.
6. Pair Firefox and test adapters on synthetic forms.
7. Exercise the responsive interface and harden privacy boundaries.
8. Package Windows scripts, document and verify installation.

## Delivery status and follow-up priorities

Windows startup now checks for a local service, offers installation through winget and prepares the selected preset on first use. Test the native installer, interrupted downloads, startup and GPU inference on Windows 11. Automated tests simulate these startup paths. Verify imported jobs and degrees before saving. Layouts without recognizable headings and dates can still require manual correction.

The package review shows the sector-specific resume and letter, checks expected profile and job details, and links to the Windows Answer Library. Verify on Windows with local Ollama. The checks do not evaluate narrative consistency or validate every claim. The Answer Library and Firefox sidebar now offer local Direct and STAR screening drafts with review and job-scoped reuse. Validate output and response times on the target Windows GPU. Synthetic forms passed in Firefox and Chromium using a simulated extension API. Native sidebar permissions, actual employer portals and attachment downloads on Windows remain unverified.

The first implementation spans all eight phases. The test suite covers a local workflow, fictional application forms, evidence validation, scheduling, profile history, duplicate rejection, exports and session boundaries. A read-only Greenhouse request returned public postings. No applications were submitted.

1. Validate installation, credential storage, native Firefox add-on and real Ollama inference on the target Windows 11 PC. The automated browser checks run on Linux. Mock Ollama responses test the output boundary. Other public feed integrations need live contract checks, including authenticated USAJOBS.
2. Expand board coverage and pagination. USAJOBS and SmartRecruiters use a first page of up to 100. SmartRecruiters can return only posting summaries. LinkedIn, Indeed, Workday, iCIMS and custom sites use intentional page imports. City distances use approximate ZIP centroids. Unknown locations, experience or salaries can survive filtering. Check grade, salary units and requirements manually.
3. Improve extraction of complex resumes, chronological employment records, additional languages and agency-specific rules. No OCR or automatic federal eligibility decision. Scoring uses keyword evidence, not duration arithmetic or employer ATS access. Validate agency instructions with the announcement.
4. Expand the conservative drafting templates and evidence ranking. Local Ollama drafts cover letter bodies and Balanced or Aggressive resume summaries. Balanced and Aggressive offer optional line-by-line experience rewrites for private and federal resumes. Review factual accuracy and extraction of wrapped bullets on more resume formats. Validate GPU memory use, latency and writing quality on the Windows RTX 4060 Ti system. PDF pagination is deterministic. Word font substitution can change DOCX layout. Verify print preview before submission.
5. Extend reviewed autofill to additional custom widgets, nested frames and additional history layouts. Current site selectors and generic standard controls are best effort. Fields can be missed. Work authorization, legal or sensitive answers, uploads and final submission remain manual. The extension has no signed distribution build.
6. Add richer revision browsing, backup import, background completion notifications and incremental state loading for very large histories. The current portable export is for inspection and manual migration. Restorable backups use an offline database copy.

## Sector search and tailoring update

Implemented separate IT searches, verified skills, shortlist generation, job-specific paired drafts and the browser workspace. Fixtures cover original-file extraction, static workspace persistence, resume and letter exports, selected posting import, federal feed mappings and eligibility checks for saving a shortlist. Live authenticated USAJOBS, real employer forms, Windows setup, the installed Firefox extension and local Ollama remain target-machine checks. Location and experience parsing are estimates. Browser storage is per device and clearing it removes personal records. Custom sources and scheduling require the installed app.

The browser dashboard now initializes without sample data. A migration test checks removal of marked sample jobs while preserving a personal job and its drafts. Existing browser workspaces update when reopened.


## Feed and page import update

Three public Greenhouse feeds were checked in an isolated desktop database. Fixture tests cover unfiltered IT collection, duplicate detection, browser refresh, selected text and structured salary extraction. Native Firefox pairing on Windows, authenticated USAJOBS, and browser network policy at the deployed origin remain to be verified. Refresh adds jobs and leaves existing tracked records intact.


## Search API integration

JSearch and Adzuna use fixed HTTPS endpoints and Windows credentials. Fixtures exercise request shapes, source labels, duplicate handling, caps, credential removal and schedule isolation. Live authenticated searches and native Credential Manager integration remain unverified. Private APIs query one US results page per refresh. Third-party index coverage and freshness vary.

## Letter quality and PDF import

Both editions use relevant first-person work examples and role-specific closing paragraphs. The letter editor flags missing evidence. Review newly generated wording and proposed priorities before sending. Existing drafts require explicit regeneration. PDF import recognizes repeated numbered headers, continued experience sections, wrapped bullets and additional project and certification headings. Extraction quality varies with PDF layout.

## Master resume style

The Master layout is available on Windows and in the browser for private and federal resumes. Automated tests check the preview, styling, role pagination, page limits and exports. Check Word pagination on Windows with the installed fonts. Unusual headings and manually changed section boundaries may need correction in Resume Studio.

## Provider diagnostics

Test JSearch and Test Adzuna use one metered request each. Fixture checks cover tracking IDs, nested responses, empty results, quota failures and redaction. Authenticated Windows calls still require the user's local service accounts. Master private resumes omit the target heading. Federal announcements remain in place.

## Geographic filter and employer diagnostics

Verified the three public starter boards in an isolated desktop database. Automated fixtures cover per-board counts, repeat imports and the shared US-only display switch. Country and location matching is approximate. Ambiguous or incomplete locations may need manual review with the switch off. Custom employer boards, authenticated providers and local Windows network conditions remain unverified for this release.

## Expanded starter feeds

Checked the public Lever Palantir, Ashby Vanta and SmartRecruiters AristaNetworks APIs through desktop discovery in an isolated database. All three returned US IT roles and descriptions. Refreshing again added no duplicates. Browser tests use fixtures. The deployed browser's network policy, personal Windows configuration and future employer board changes remain unverified. SmartRecruiters currently reads the first 100 postings per board, then fetches new IT details within a time budget.

## Federal pagination and travel

Fixture checks cover 361 announcements across four pages, USAJOBS travel codes and missing-field lookup, grouped series, interrupted and repeated pages, retry behavior, the five-series search and browser interactions. Authenticated live USAJOBS results and target Windows performance remain unverified.

## Private search pagination

Desktop JSearch cursor and Adzuna numbered searches use independent page and request limits. Fixture tests cover overlapping, empty and repeated pages, partial results, usage limits, one-request connection tests and scheduled searches. Authenticated searches still require verification on Windows. SmartRecruiters board pagination was checked on the public Arista Networks board. Details remain subject to the per-refresh time budget.

## Activity history

Verified summary-only feed logging, browsing beyond 200 stored events, optional legacy import rows, and stable pagination while new activity arrives using disposable databases. Native Windows verification remains outstanding.

## Single-request searches

JSearch batches use the documented search-v2 num_pages parameter with a 20-page ceiling. Local limits reserve credits before transmission. Adzuna results_per_page defaults to 50 with a configurable local ceiling of 500. The public Adzuna schema specifies no maximum. Authenticated response sizes, account-specific limits and live billing remain unverified. Tests use simulated provider responses.

## State-first discovery and posting review

Use fixture tests for saved progress, state and nationwide scope, API credit limits and local field suggestions. Native Windows geolocation, provider-specific cursor lifetime, pagination on changing live results and actual billing remain unverified. State detection is an approximate nearest-ZIP suggestion. Manual selection is available. Field suggestions are local heuristics and can miss unusual wording.

## Daily JSearch discovery

Fixture coverage includes five-page batches, separate daily and historical continuations, date rollover, reserved history credits, partial failures, state transitions, credit caps and duplicate handling. Actual provider billing, cursor lifetime, the precise boundary of JSearch’s today filter and native Windows behavior remain unverified. A completed daily search may miss listings posted later that day until a restart or historical refresh.

## Expanded JSearch

Tests cover a simulated 3,000-listing import, local and national allocation, rollover, quota pacing, empty and repeated batches, partial failures and the credit dashboard. The duplicate candidate index is checked against the previous comparison logic. Native Windows performance with long-running searches and large historical databases remains unverified. The interface still loads saved jobs in memory. Actual provider billing, time windows and cursor longevity require live account verification.

## JSearch credit presets

Tested Free, Pro and Custom selection, restoring a saved custom pair after reload, larger account limits, invalid values and existing usage. The free daily pace is JobForge's estimate. Native Windows controls, provider billing and high-volume performance above 300 credits per run remain unverified.

## Job selection and document history in 1.6.0

Fixture tests exercise direct job actions, independent studio selection, prioritized search, pagination, draft preservation and archived text. The browser stores revisions locally from this version forward. Older browser revisions that were overwritten are unavailable. Native Windows testing and performance with very large revision histories remain open.

## Adzuna discovery in 1.7.0

Tests simulate a paced 160-request day, independent usage, trial exhaustion across older records, rate limits, state and national searches, specialty rotation, daily rollover, history reservations, repeated pages, restart, recovery and the Windows controls in Chromium. Verify native Windows operation and authenticated response sizes, billing periods and live data coverage separately. Pro limits require manual entry. The 25-call activation allowance is treated as a one-time local cap. Usage outside this database cannot be observed.

## Windows background startup in 1.8.0

Tested desktop-only API boundaries, shortcut replacement and opt-out with temporary files, duplicate-launch handling, simulated tray actions, noninteractive Ollama startup, responsive Chromium controls and a real loopback server draining a scheduled database write. Verify first-run PowerShell setup, Start menu and sign-in shortcuts, Win32 tray behavior, duplicate launch locking and shutdown during a long import on Windows 11. Closing a browser tab leaves the server running. Windows logoff and forced shutdown can interrupt active work.

## Windows job notifications in 1.9.0

Fixture tests cover combined manual and scheduled search summaries, duplicate and category suppression, settings changes during searches, older workspaces, tray loss and preference persistence through the UI. Verify native banner delivery with the Windows 11 notification settings on the target computer. Windows can suppress alerts under Do not disturb.

## Job management and posting age in 1.10.0

Disposable desktop and browser fixtures cover re-evaluation, matching, repeat runs, manual edits, structured data, protected records, stale reset confirmation, credit history and both age filters. Older records lack complete field provenance. The app conservatively retains likely source values and ambiguous manual imports. Verify performance with a large personal database and native Windows upgrade separately. No live feeds or personal data were used in these tests.

## Tray shutdown in 1.10.1

The tray uses a native submenu for cancellation or graceful shutdown. Tested the menu actions with pystray 0.19.5 using its dummy backend, the BAT stop signal with a temporary workspace and the in-app controls in Chromium. Verify Windows 11 mouse and keyboard interaction with the actual tray, especially with an active import. Native shell testing was unavailable on Linux.

## Federal experience and qualification parsing in 1.10.2

Checked desktop and browser fixtures for numbered competencies, punctuation, repeated qualification text, degree and service requirements, mixed grades, lower-grade references, manual overrides and separate skill matching. The experience bands are approximate. Irregular source layouts, incomplete excerpts and non-GS pay plans may require review. Live announcements and a native Windows upgrade were not tested.

## Recommended Jobs and Adzuna in 1.10.3

Tests use fixture search results, old combined contract data and pasted qualifications. They check the dashboard cutoff, exclusions, structured fields, protected edits, link retention, recalculated scores and the full-description workflow. Native Windows and authenticated Adzuna searches remain unverified. Adzuna limits search descriptions to 500 characters. Verify inferred details against the original listing.

## Local Adzuna enrichment in 1.11.0

Fixture tests cover the five supported sources, duplicate imports, credit accounting, protected edits, preserved application data, score changes, scheduled drafts, ambiguous openings and browser controls. Live provider coverage, match accuracy on real listings and the native Windows upgrade remain unverified. Different employer names and job titles may prevent a match. Shared boilerplate and reposted positions can make matching uncertain. Longer text can still omit requirements. The Firefox extension is unchanged.

## Windows identity, document removal and navigation in 1.12.0

Checked the GUI host with a cross-compiled Windows executable and a stand-in runtime for argument handling. Setup checks the installed Python runtime, executable name, environment and app imports before updating shortcuts. Verify Task Manager display, tray behavior, sign-in launch, upgrade and fallback on Windows 11. Linux browser and API fixtures cover removal of current and archived documents, preservation of submitted snapshots and other versions, confirmation, stale requests, saved thresholds, and navigation between Settings and the workspace.

## Match review and job expiration in 1.13.0

Fixture tests cover administrative text, preserved eligibility checks, qualification matrix consistency, availability boundaries, missing and returning employer listings, protected records, stale cleanup previews and retention of usage and search progress. Browser checks cover the score breakdown, the US-only filter on older Adzuna imports and expiration controls. Verify native Windows scheduling and future live provider changes. A complete board can temporarily omit a live job, and estimated expiration can miss extensions. Review protected listings and agency instructions directly. Scoring uses text overlap and may understate transferable experience or overstate matches on short descriptions.

## Clearance filtering and skill review in 1.14.0

Fixtures check active, optional, obtainable and unspecified clearance requirements, sector switching, the saved display preference, skill suggestions and directional skill coverage. The filter interprets text and can miss unusual or contradictory requirements. Review the full announcement. Suggestions can miss indirect experience and require user verification. Native Windows setup and live job sources remain unverified in this release.

## Local skill review and startup in 1.15.0

Automated fixtures exercise the local model boundary, invalid evidence references, duplicate filtering, offline fallback, unsaved review controls and startup indicator. Validate latency, quality and evidence selection using the installed Ollama model on Windows. Extracted quotes come from input lines, but the interpretation can still be inaccurate. Very long resumes may exceed the eight-batch limit.

## GitHub Desktop upgrades in 1.16.0

The main branch now includes the Windows interface. Startup checks the runtime requirements before loading application dependencies. Tests cover unchanged requirements, changed requirements, failed installation and retry, launching without site packages, and bundled entry assets. Verify shortcuts, silent pip execution, Python package upgrades and the tray on a native Windows installation. Stop the app before pulling changes. Pip does not guarantee rollback after an interrupted update.

## Skill review clarity in 1.16.1

Browser tests cover the skill heading and evidence labels, draft additions, the unsaved count, verification shortcut and persistence after saving. An unsaved draft is still lost on navigation or reload. Native Windows display scaling remains unverified.

## Workflow documentation

The offline source index covers tracked files, direct Python calls through project imports, frontend module imports and desktop routes. Follow the numbered workflows for callbacks, dynamic dispatch and browser messages. Recheck native Windows startup, real provider responses and local model behavior on the target machine when those paths change. This documentation update used automated fixtures.

## Employer descriptions in 1.18.0

Public index and description formats checked for MV Transportation, Sedgwick and Leidos. Coverage is limited by current public listings, title changes and location differences. Extend the allowlist only after verifying each employer's public interface. The grouped review also works for repeated excerpts from other employers. Automatic drafting settings and existing drafts are unchanged. The packaged Windows host, live paid providers and long-running retry intervals on a Windows machine remain unverified.

## Scheduled drafting and history in 1.19.0

Scheduled preparation skips incomplete Adzuna postings in both automatic modes. Existing drafts and job statuses remain unchanged. The history selector deletes explicit versions together, with stale-selection rollback and submitted snapshots preserved. Targeted tests cover desktop and browser storage, cross-page selection and partially described high matches. Native Windows and real provider accounts remain untested for this change.

## Bulk status changes and unread notifications in 1.20.0

Shared checkboxes cover job lists and pickers, including the tracker board and incomplete Adzuna selection. Status updates preserve the same job history and submission rules as individual changes. The browser remembers viewed review events and cleared follow-ups on this device. Targeted tests cover stale batches, application snapshots, queue cleanup, read persistence and another review after a status change. Cross-browser read synchronization is outside this implementation. Native Windows was not exercised.

## Expanded JSearch batching in 1.21.0

Expanded searches accept a 1–20 page cap. Raw result counts drive the short-response fallback, independent of IT filtering and deduplication. Fixtures cover 200 jobs in a full response and 2,810 raw listings across 281 calls with 300 credits reserved when every response contains ten jobs. The latter includes the initial 20-credit reservation. These are controlled examples. Native Windows, account-specific response sizes, live throttling and actual billing remain unverified.

## Expanded search recovery in 1.22.0

64 targeted checks passed for provider parsing, retry sizing, delayed retries, outage stops, daily limits, saved pagination, topic rotation and browser settings. A simulated JSearch 504 twice followed by success used 20, 5 and 1 credits. A simulated Adzuna 400 on page 2 at 50 resumed at page 3 at 25 and retained that size after interruption. Actual billing, provider availability, account-specific rejection causes and native Windows behavior remain unverified.

## Adzuna diagnostics in 1.22.1

71 targeted checks passed, including staged parameter rejection, probe isolation, daily and rate limits, continuation after partial recovery, credential protection and provider settings. Live Adzuna behavior, actual billing, the cause of the reported HTTP 400 and Windows startup remain unverified.

## Adzuna enrichment and recommendations in 1.23.0

Removed sort_dir, strengthened local evidence and isolated incomplete Adzuna listings from recommendations. Added board discovery, structured public detail lookup, durable hourly limits and source controls. 79 targeted tests passed, covering supported feed fixtures, sorting, budgets, scheduling, protected jobs, retries, expiry, review, recommendations and responsive dashboard controls. No live provider calls or native Windows testing. Actual public coverage, provider permissions, response formats and enrichment rate remain unverified. SmartRecruiters background inventory is limited to its first 100 jobs. No completeness score, model-based extraction or extension changes in this release.

## Recommended job preparation in 1.24.0

Desktop document preparation now evaluates existing and new matches after workspace changes, including manual imports and delayed enrichment. One-time requests and daily counts persist in SQLite. The queue skips deleted drafts during automatic passes. 38 targeted checks passed for the worker, limits, package integrity, stale data, late enrichment, settings, browser layouts, review notifications and shutdown. Native Windows tray delivery, live Ollama output, workload performance on a large personal database and filter interpretation across all employer wording remain unverified.

## Configurable background checks in 1.24.1

The rolling hourly cap defaults to 360 and accepts 1–1,000. A batch of 12 starts every two minutes at the default when capacity allows. 17 targeted tests passed for queue timing, persistence, validation, prior usage, public source fixtures and responsive dashboard controls. Live throughput and native Windows startup remain unverified.

## Enrichment diagnostics in 1.25.0

Job Management now shows reasons, paginated job details and source performance. The worker honors site cooldowns, retries temporary failures and separates restricted or missing pages from uncertain matches. Earlier checks may lack HTTP details. The default remains 360 checks per hour.

41 targeted queue, enrichment and browser tests passed with fixtures. Live source behavior and native Windows startup remain unverified.

## Enrichment detail layout in 1.25.1

Document comparison styling now applies only to the editor. Enrichment rows use the dashboard theme and follow the height of their contents. Three browser tests passed for the enrichment dashboard at desktop and phone widths, document history and skill review. Native Windows rendering remains unverified.

## Employer-first enrichment in 1.26.0

The worker now compares stored jobs on startup, prioritizes available employer routes, groups verified duplicates and reports host health. Five candidate Workday indexes and 16 candidate boards expand discovery.

49 fixture tests covered matching, duplicate protection, routing, cooldowns and local comparisons. Three browser tests covered source health, local enrichment and recommendations. Live route availability, native Windows startup and actual completion rates on personal data remain unverified.

## USAJOBS field repair in 1.26.1

Refreshes recover structured schedule and appointment categories. Federal experience filters include estimates for numbered GG and IC grades and NH bands. Unrecognized pay systems still require sufficient evidence in the listing.

13 backend and two browser tests passed for USAJOBS parsing, pagination, duplicate updates, protected edits, job management and federal filtering. Live authenticated USAJOBS payloads and native Windows rendering remain unverified. Closed announcements may no longer return the codes needed to repair old imports.

## Cover letter voice in 1.27.0

Ollama instructions and both templates favor a relevant example over a fixed introduction. The method label distinguishes template writing from local model prose. 39 targeted tests passed for writing, factual checks, fallback, document generation and the browser workspace. Ollama responses were simulated. Native Windows rendering and live model writing remain unverified.

## Two-paragraph letters in 1.28.0

Fresh cover letters introduce the opening and employer before related achievements. Missing discovery sources prompt review. Existing drafts are unchanged. The employer context comes from the posting. 54 targeted tests passed covering writing, source and paragraph checks, evidence, browser exports and package preparation. Live Ollama writing and native Windows startup remain unverified.

## Three-paragraph letters and source availability in 1.29.0

New letters prioritize verified evidence for distinct duties and close separately. The queue can resume at the earlier of two site deadlines and shows ready and cooling jobs by host. 92 targeted tests passed covering letter writing, evidence, browser exports, package preparation, source cooldowns and the enrichment dashboard. Native Windows startup, live Ollama and live providers remain unverified.

## Federal announcements and employer lookups in 1.30.0

New and returning USAJOBS listings retain available duties, requirements, evaluation, application and document sections. The interface flags likely email and direct submission instructions for manual verification. Adzuna enrichment can use additional JSearch board hints, retrieves smaller Greenhouse indexes and explains blocked public-only jobs. 74 targeted tests passed across imports, duplicate refreshes, enrichment, job management, materials and browser views. Native Windows and live provider payloads remain unverified. Detection depends on agency wording and cannot resolve missing sections or provider access restrictions.

## Draft approval and local writing in 1.31.0

Resume Studio shows pending and approved wording and can select the edited line. The cover letter writer checks broader work examples when a template misses, with direct evidence first. An explicit Ollama retry keeps the current draft on failure. Local model checks can restart a stopped Windows service. The header and Settings show the build number. 75 targeted tests passed for writing, validation, startup, retry, skill review, package generation, browser workflows, approvals and downloads. Native Windows and live Ollama generation remain unverified.

## Firefox pairing and application review in 1.32.0

The popup verifies each key over the local extension API and separates import readiness from assisted autofill and page access. Settings supports copying a newly issued key. The sidebar can search saved jobs and the scanner recognizes additional contact fields and accessible embedded forms. 19 focused tests passed across desktop controls, API access, key rotation and revocation, imports and application review. All 13 extension fixtures also passed in Firefox. A temporary extension with a test driver in isolated Linux Firefox paired against a local test server, reopened, retained its key after an invalid entry and accessed synthetic jobs and reviewed answers. Native Windows, persistent installation and live employer sites remain unverified. Temporary add-ons must be loaded again after Firefox restarts. Third-party frames and closed shadow roots may require manual entry.

## Desktop performance, discovery and local writing in 1.33.0

SQLite revision 002 indexes changes and worker selection. The desktop refreshes changed jobs in pages, reuses match evidence and records publication dates and source links. Source Analytics shows retained outcomes, usage, search yield and optional cost estimates. Salary normalization and skill evidence feed matching. Local writing adds verified achievements, preferred letter style, optional editing, paragraph proposals and studio checks.

162 targeted tests passed across migration, paged updates, matching, source activity, posting identity, draft and application handling, and eight browser scenarios. In a local synthetic API check with 1,500 postings, unchanged reads fell from 5,167,043 to 5,321 response bytes and a one-row change used 8,872 bytes. Initial synchronization still loaded all records. Results depend on the profile, records and machine. The test suite used simulated HTTP and Ollama responses. A native Windows upgrade, live provider data and writing quality on the user's installed model remain unverified. Repost signals, inferred skills and full-time pay estimates need human confirmation.

## System default browser in 1.33.1

Foreground starts, tray opens and requests to reopen the running server use the current Windows HTTP association. Sign-in stays in the background. If the shell cannot open the link, JobForge displays the local address for manual use.

All 17 desktop and update tests passed. Windows shell calls were simulated on Linux. On a Windows PC with Firefox installed, verify the shortcut and tray with another browser as the default and confirm that a change to the default takes effect on the next open.

## Resume section recovery in 1.34.0

Desktop and browser imports share a heading vocabulary. They handle common decorated or split labels, inline sections, Word tables and text PDFs with distinct column headings. A draft can compare and selectively apply sections from its linked original without altering the saved version. Unassigned lines remain available for review.

15 desktop checks and two browser checks passed with synthetic fixtures. They cover section boundaries, unknown text, table and column order, wrapped lines, school and role records, profile versions, draft exports and selective replacement. No original failing file was available for this report. Image-only scans still require OCR. Rotated pages, floating text boxes, overlapping columns, ambiguous dates and unlabeled content may require manual review. Native Windows operation was not tested.

## Posting coverage, local recommendations and evidence in 1.35.0

57 focused fixture checks passed on Linux. They cover the SQLite sector upgrade, JSearch and employer data, Ashby response boundaries, desktop and standalone browser workflows, Firefox content script behavior in Chromium, match evidence, local filters, and automatic preparation. No live account, native Windows or Firefox testing was performed. The user's own database was not modified.

HTTP 403 responses still prevent collection from restricted sources. Dynamic layouts and unlabeled sections can require a manual selection. Distance uses an approximate local ZIP index. Confirm remote residency rules, mandatory technologies, alternatives and grade equivalence against the employer's full posting. The reviewed profile stays unchanged.

## Source controls and private match review in 1.36.0

85 distinct focused checks passed using synthetic records and provider responses. They cover source exclusions, pagination, credit limits, federal imports, grouping with explicit HTTPS ports, the independent Adzuna page preference, and desktop analytics and settings in Chromium. Native Windows, live provider filtering and Firefox remain unverified. A site may supply a summary without marking it partial. The website audit shows the stored criteria and cannot establish completeness or candidate eligibility. No automatic subscription, scoring or credential changes are made.

## Saved posting recovery in 1.37.0

Added shared description checks and withheld definitive matches for flagged postings and preference-only scores. Incomplete jobs are excluded from automatic and batch preparation. Source Analytics retains the raw evidence for review, including a website filter for flagged scores above 75% outside Adzuna. The desktop can request one supported public page. The optional Firefox listener checks a supported address with the paired desktop before extracting the posting. Both paths require one eligible saved job and preserve manual corrections and drafts.

Verified the production web build and 87 focused checks across scoring, qualifications, preparation, catalog sync, enrichment, desktop UI, posting recovery and extension fixtures. Chromium simulated the Firefox APIs. No live employer forms, provider requests, Windows host, real Firefox permissions or production page layouts were tested. Confirm optional permissions, badge updates, dynamic pages and coverage on Windows. Text length, section patterns and page identity are estimates. Unsupported redirects, generic application forms, access restrictions and partial publisher copies can still require manual review.

## Retire Adzuna in 1.38.0

Removed Adzuna discovery, account controls, request budgets, public-page retries and background enrichment. JSearch ignores Adzuna publishers and destinations without changing the upstream query identity. Existing employer feeds, USAJOBS, paired Firefox recovery and on-demand public checks remain available. Migration 004 archives untouched incomplete imports locally while preserving full and protected records. Settings can restore the original IDs. The archive is included in desktop backups and removed with a full workspace erase.

95 focused checks passed across the upgrade, restore, catalog, provider limits and pagination, scheduling, matching, draft safeguards, public posting and Firefox recovery endpoints, settings and analytics. The Vite production build and Ruff checks passed. Testing used synthetic data and Chromium. Native Windows startup, live services and the user's desktop database were not tested. Local retirement does not change provider subscriptions or revoke external API keys.

## Delete individual listings in 1.39.0

Open the job and select **Delete listing**. Review the title, employer, status and linked work before choosing **Delete permanently**. This works for Firefox imports and other listings. Deletion removes tracking history, notes, drafts, saved versions and answers specific to that job. Shared answers, other jobs and your master resume stay intact. A future search or import can add the listing again.

### Upgrade

Stop JobForge, pull main in GitHub Desktop and run START_JOBFORGE.bat. The compiled interface is included. No database reset or extension reinstall is required.

### Verification

Five fixture checks passed covering Firefox imports and stale confirmations, cancel and delete through reload, catalog updates, bulk reset protections and field review. The production UI build and Ruff passed. Browser interaction was checked in Chromium. Native Windows, live Firefox and browser-only storage were not tested.
