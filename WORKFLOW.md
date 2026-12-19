# How JobForge works

Start with a task below. Each step names the file and function to look for. Follow the steps in order, or open WORKFLOW.html from your checkout for a searchable file index, callers and API routes.

On Windows, the screen sends a request to Python on your computer. Python reads or updates SQLite and returns the result. A GET reads data, a POST asks for an action and a DELETE removes something. In a path like /api/jobs/{id}/prepare, {id} identifies the selected job.

## Start and stop JobForge

1. [START_JOBFORGE.bat](START_JOBFORGE.bat) checks the saved host choice. If setup is incomplete it runs [SETUP_JOBFORGE.ps1](SETUP_JOBFORGE.ps1).
2. [server/dependencies.py](server/dependencies.py) `sync` checks the Python installation against requirements.txt. [server/windows_host.py](server/windows_host.py) `build` compiles [server/JobForge.cs](server/JobForge.cs) for the named Windows process. The fallback is pythonw.exe.
3. [server/launch.py](server/launch.py) `main` claims the workspace, checks dependencies on normal starts and runs [server/local_setup.py](server/local_setup.py) `main` for local writing when applicable. It starts the web server on 127.0.0.1 port 3000. After startup, `monitor` uses `open_browser` for foreground launches, the tray menu and requests to reopen a running instance. On Windows, `os.startfile` passes the local URL to the current default HTTP handler. Sign-in startup keeps the browser closed.
4. [server/main.py](server/main.py) `lifespan` calls [server/db.py](server/db.py) `migrate` and [server/workflow.py](server/workflow.py) `start_scheduler`. Closing a browser tab can leave this process running.
5. [server/main.py](server/main.py) `stop_desktop` handles the in-app stop request. [STOP_JOBFORGE.bat](STOP_JOBFORGE.bat) offers another way to signal the launcher.

## Open the dashboard

1. [web/index.html](web/index.html) loads [web/src/main.tsx](web/src/main.tsx) `App`. Its `refresh` function asks [web/src/api.ts](web/src/api.ts) `request` for GET /api/state.
2. [server/main.py](server/main.py) `state` uses [server/db.py](server/db.py) `rows` and `latest` to read jobs, settings and the latest profile. Each job gets a match report and availability label.
3. [web/src/suggestFields.ts](web/src/suggestFields.ts) `suggestFields` fills gaps for display. [web/src/Overview.tsx](web/src/Overview.tsx) `Overview` turns the snapshot into lists, charts and application stages.
4. [web/src/Editors.tsx](web/src/Editors.tsx) `ActivityLogs` separately requests GET /api/activity. [server/main.py](server/main.py) `activity` returns just the requested page.

### Refresh a large desktop library

1. [migrations/versions/catalog.py](migrations/versions/catalog.py) upgrades the previous schema, backfills the job index and tracks inserts, updates and deletions within the same SQLite transaction. Deleting a job retains only its ID and change position in that index.
2. [server/catalog.py](server/catalog.py) `plan` checks the profile, relevant preferences, calendar day and client cursor. GET /api/catalog calls `page` for at most 250 changes at a time. Each page uses a common upper bound.
3. [web/src/main.tsx](web/src/main.tsx) `refresh` commits the new cursor after all pages arrive. It discards stale responses and reuses unchanged jobs. [web/src/clearance.ts](web/src/clearance.ts) caches the visibility check by job object. Full snapshot callers still use GET /api/state.

## Upload a resume and verify skills

1. [web/src/Editors.tsx](web/src/Editors.tsx) `Profile` sends the file to POST /api/import. [server/main.py](server/main.py) `upload` stores the original separately from the editable draft.
2. [server/profile.py](server/profile.py) `parse_resume` uses [server/resume_sections.py](server/resume_sections.py) to read Word tables, check PDF columns and identify boundaries. [server/resume_sections.json](server/resume_sections.json) supplies the field names and heading aliases for both desktop and [web/src/resumeSections.ts](web/src/resumeSections.ts) in the standalone browser. `structured` turns employment and education into editable Windows autofill rows.
   - [web/src/ResumeReview.tsx](web/src/ResumeReview.tsx) requests POST /api/reparse/{id} for a saved original. The desktop reads the stored bytes. [web/src/browserStore.ts](web/src/browserStore.ts) reads the browser copy. Neither path adds another file or saves a profile.
   - Applying selected sections changes the draft only. Unassigned lines appear for manual review. Check employment and education and rebuild autofill records separately to protect manual corrections.
3. [web/src/skillSuggestions.ts](web/src/skillSuggestions.ts) `skillSuggestions` uses known patterns. For a local AI review, [web/src/SkillReview.tsx](web/src/SkillReview.tsx) `review` sends the draft to POST /api/profile/skill-review.
4. [server/main.py](server/main.py) `review_skills` calls [server/skill_review.py](server/skill_review.py) `suggest`. It numbers passages, runs `analyze` through the local worker and checks returned evidence references.
5. Accepting a skill changes the draft. Save a verified version to call [server/main.py](server/main.py) `verify` via POST /api/profile. [server/db.py](server/db.py) `add` stores the version. Refresh then recalculates matches.

## Set up sources and start a search

1. [web/src/Editors.tsx](web/src/Editors.tsx) `Settings` sends preferences to [server/main.py](server/main.py) `configure`. The separate `credentials` and `save_provider` handlers use the system keyring for secrets.
2. [web/src/LocationPreference.tsx](web/src/LocationPreference.tsx) `save` records a preferred state. [web/src/SearchPortal.tsx](web/src/SearchPortal.tsx) `source` sends the search scope to POST /api/search.
3. [server/main.py](server/main.py) `search` calls [server/workflow.py](server/workflow.py) `discover`. Automatic runs enter through `schedule` while the server is running. Both reach `_discover`.
4. [server/feeds.py](server/feeds.py) `fetch` dispatches employer boards and USAJOBS. `usa_search` uses `usa_pages` for federal results. `normalize` translates provider fields into JobForge records. `federal_text` assembles labeled sections and separates submission instructions from qualifications. `repair_federal` updates returning listings while retaining corrections. [web/src/FederalApplication.tsx](web/src/FederalApplication.tsx) flags submission wording in search and expands instructions in job details. `federal_categories` reads USAJOBS schedule and offering codes and names. [server/workflow.py](server/workflow.py) `repair_federal` refreshes structured fields on matching announcements while preserving edits. [web/src/discovery.ts](web/src/discovery.ts) `experienceEstimate` labels GS, GG, IC and NH estimates separately from GS filtering.
5. To narrow existing results, [web/src/discovery.ts](web/src/discovery.ts) `searchJobs` compares filters locally. Changing these filters costs no search credits.

## Check where a posting belongs

- [server/aggregators.py](server/aggregators.py) `private_page` requests the publisher exclusion and skips official listings identified by `convert`. The exclusion belongs to the saved search identity. [web/src/Editors.tsx](web/src/Editors.tsx) can add all five series to the draft source list. Saving makes them available to the next scheduled run. [web/src/Openings.tsx](web/src/Openings.tsx) groups legacy summaries by exact USAJOBS announcement number and prefers the official posting. [migrations/versions/jsearch_sector.py](migrations/versions/jsearch_sector.py) applies the correction once to saved feed records without overriding edited sectors.
- [server/feeds.py](server/feeds.py) `complete_text` combines separate sections with the introduction. [server/employer_pages.py](server/employer_pages.py) checks public structured and visible posting content. [server/workflow.py](server/workflow.py) `repair_description` accepts longer text for the same unchanged JSearch or Lever posting.
- [extension/content.js](extension/content.js) `combinedPosting` supplements the first description with labeled sections. A deliberate selection takes precedence. The user reviews the capture before using it.

## Follow JSearch and Adzuna credits

1. [web/src/Editors.tsx](web/src/Editors.tsx) `JSearchLimits` and `AdzunaLimits` set local budgets. [web/src/SearchCredits.tsx](web/src/SearchCredits.tsx) displays usage. The provider controls the actual subscription.
2. [server/workflow.py](server/workflow.py) `_discover` chooses the search strategy. [server/aggregators.py](server/aggregators.py) `query_plan` finds the saved position for standard searches. `private_search` continues pages or `recent_first` checks fresh results alongside history.
3. For expanded searches, [server/expanded.py](server/expanded.py) `ExpandedSearch.run` distributes the budget. `consume` advances a search within its allocation. Its `fetch` method retries transient failures with backoff, reduces JSearch batches and runs one staged Adzuna diagnostic after HTTP 400 or 422. It adds optional fields individually through `private_search`, realigns offsets when the size changes and reuses the last in-scope page if sorting fails. `adzuna_reason` extracts only recognized error words from structured responses. Each attempt uses the same reservation path. Only accepted pages advance the saved position. The activity report separates successful and failed reservations. The JSearch batch cap limits requested pages per call. A one-page response to a larger request can switch the rest of the run to single pages.
4. [server/aggregators.py](server/aggregators.py) `reserve` accounts for usage, `private_page` requests provider data and `convert` translates each posting. The raw response count is recorded before conversion for the Expanded JSearch summary. `save_progress` or the expanded plan's save method records where to resume.
5. Page contents can shift as new jobs arrive. A recent pass can revisit a posting. The import step checks for duplicates before creating another job.

## Import, enrich and re-evaluate jobs

1. [server/workflow.py](server/workflow.py) `_discover` checks [server/jobs.py](server/jobs.py) `it_role`. `ingest` uses `JobIndex` to find existing jobs. Manual imports reach the same storage logic through [server/main.py](server/main.py) `create`.
2. [server/adzuna_fields.py](server/adzuna_fields.py) `backfill` repairs fields on repeat imports. [server/enrichment.py](server/enrichment.py) `enrich` looks for a fuller local copy without spending JSearch credits.
3. [server/workflow.py](server/workflow.py) `_discover` records source summaries and calls [server/desktop.py](server/desktop.py) `notify_jobs` with private and federal counts when appropriate.
4. [web/src/JobManagement.tsx](web/src/JobManagement.tsx) `perform` requests a preview or a confirmed action. POST /api/job-management/review leads to [server/job_management.py](server/job_management.py) `review` for stored jobs.

## Compare openings, compensation and source results

1. [server/workflow.py](server/workflow.py) `import_rows` uses the lightweight index to narrow the import batch before reading job bodies. [server/jobs.py](server/jobs.py) `same` checks provider references, normalized URLs and corroborating text. [server/openings.py](server/openings.py) `remember` saves alternate links and possible repost dates. The Adzuna confidence checks still control automatic excerpt replacement.
2. [server/catalog.py](server/catalog.py) `listing` attaches an opening comparison key and the estimate from [server/openings.py](server/openings.py) `annual_pay`. [web/src/Openings.tsx](web/src/Openings.tsx) `linkOpenings` connects stored copies and `collapse` selects a visible representative after filters. The tracker retains individual records.
3. [server/expanded.py](server/expanded.py) `consume` tags each result with its first search term. [server/workflow.py](server/workflow.py) `_discover` stores yield counts for each source. GET /api/source-analytics in [server/main.py](server/main.py) returns those counts and local reservations. [web/src/SourceAnalytics.tsx](web/src/SourceAnalytics.tsx) `summary` combines them with retained job outcomes. Saving prices uses POST /api/settings.

4. [web/src/PrivateMatches.tsx](web/src/PrivateMatches.tsx) uses the current catalog to count stored private listings by application hostname before grouping. Selecting a site reveals scores in pages of ten. Job details and Private Jobs share the warning for perfect scores based on limited evidence.

## Retrieve and review employer descriptions

The Adzuna public page checkbox saves `adzuna_pages` through the description control endpoint. [server/public_sources.py](server/public_sources.py) checks this preference for scheduling and actual requests. Disabling the website leaves the paid API, employer sites, saved comparisons and separate employer feeds alone.

1. [server/main.py](server/main.py) `lifespan` starts [server/description_queue.py](server/description_queue.py) `start` alongside scheduled searches. Its `startup_compare` runs the enabled local comparison against saved inventory before background requests. Its `batch` prioritizes available employer routes and groups dated copies with matching employer references. It selects eligible Adzuna excerpts from SQLite and skips paused, protected, expired and cooling-down items. If several sources are cooling down, the earliest available route can resume first. The dashboard counts each eligible job once per host, so the host totals can overlap.
2. [server/public_sources.py](server/public_sources.py) `directory` combines supported saved links, user settings, verified feeds and candidate board IDs. JSearch conversion stores only validated board hints from alternate links for discovery. Greenhouse inventory uses an index and numeric IDs for matching titles. The queue reports jobs with only a blocked Adzuna route and the public reader distinguishes timeout, size, encoding and network failures. `routes` orders employer indexes and boards before public Adzuna pages. Failures on one origin allow independent lookups to continue. `lookup` checks public data and `inventory` normalizes employer feeds. Confirmed board IDs flow to [server/workflow.py](server/workflow.py) `discovered_boards` for later private refreshes. The hourly limit in [web/src/JobManagement.tsx](web/src/JobManagement.tsx) goes through POST /api/job-management/descriptions/limit to `set_limit`. The worker uses `cadence` to set batch timing, rechecks the saved limit before starting each job, reserves each check in SQLite and limits concurrency to three jobs, with serialized requests per host.
3. [server/employer_pages.py](server/employer_pages.py) `PublicPages.lookup` checks the employer's public index and reads candidate pages. `extract` reads JobPosting data or the Leidos description. `select` checks location and evidence using [server/enrichment.py](server/enrichment.py) `choose`.
4. [server/description_queue.py](server/description_queue.py) `commit` rechecks the record before [server/job_management.py](server/job_management.py) `reparse` rebuilds inferred fields. An unsuccessful check keeps the excerpt. [server/enrichment_stats.py](server/enrichment_stats.py) classifies failures and aggregates checks and successes by source. Temporary failures receive a retry time. Other outcomes wait for review or a new source.
5. [web/src/JobManagement.tsx](web/src/JobManagement.tsx) `EmployerChecks` displays counts and controls sources, retry and pause. Selecting a category or reason loads compact, theme-aware rows that stack in narrow panels through GET /api/job-management/description-issues. The source health panel reads saved host deadlines and last enrichment times. Blocked jobs share a deadline without consuming hourly slots. The worker rechecks each verified copy before saving and leaves siblings pending after a failed lookup. `GroupReview` requests matching excerpts from `review_groups`. After confirmation, `approve` updates only the selected jobs. Existing drafts stay unchanged.
6. [web/src/api.ts](web/src/api.ts) `recommended` excludes incomplete Adzuna listings from Overview and Recommended Jobs. Full descriptions must still meet the threshold.

## Understand a match percentage

[server/competencies.json](server/competencies.json) supplies the action patterns and specialty list to [server/fit.py](server/fit.py) and [web/src/localMatch.ts](web/src/localMatch.ts). Evidence from separate lines can support distinct parts of a requirement. Unverified core specialties cap the score at 25%. The report includes the missing specialties and local-area decision. [web/src/main.tsx](web/src/main.tsx) `RecommendationArea` saves the same preferences used by [server/jobs.py](server/jobs.py) `nearby` and [web/src/discovery.ts](web/src/discovery.ts) `nearby`. [web/src/api.ts](web/src/api.ts) `recommended` filters the displayed recommendations and [server/preparation.py](server/preparation.py) `score` limits automatic drafting.

1. [server/jobs.py](server/jobs.py) `match` compares job skills with [server/skills.py](server/skills.py) `matching_skills` from the saved skills field. [server/fit.py](server/fit.py) `inventory` extracts supporting lines and sets of employment months. `duration` compares unambiguous private requirements with those months. The bounded score cache also includes the current month, relevant settings and salary estimate.
2. [server/qualifications.py](server/qualifications.py) `required_rows` groups requirements. `scored_requirement` decides what counts, while `verification_flags` collects items for applicant review.
3. [server/jobs.py](server/jobs.py) `match` weights categories with available scores, including pay and location when known. A confirmation flag can change the recommendation without subtracting percentage points.
4. [web/src/Editors.tsx](web/src/Editors.tsx) `JobDetails` displays the report. For federal jobs [server/main.py](server/main.py) `federal_review` calls [server/federal.py](server/federal.py) `matrix` to show evidence by requirement.
5. [web/src/main.tsx](web/src/main.tsx) `App` applies visibility preferences. [web/src/api.ts](web/src/api.ts) `recommended` checks the threshold. [web/src/MatchInsights.tsx](web/src/MatchInsights.tsx) `summarize` counts recurring gaps.

## Tailor a resume and cover letter

1. [web/src/Preparation.tsx](web/src/Preparation.tsx) saves automatic limits, mode and filters and sends one-time job IDs to [server/main.py](server/main.py) `prepare_recommendations`. [server/preparation.py](server/preparation.py) `start` monitors workspace changes and local midnight. `candidates` prioritizes explicit requests and ranks automatic matches. `prepare` composes missing documents outside the database transaction and rechecks the profile, settings, posting and budget before saving. `finish` updates daily counters and review status. The in-app bell and [server/desktop.py](server/desktop.py) `notify_ready` report completion.
2. [web/src/JobTools.tsx](web/src/JobTools.tsx) `JobSelect` identifies the posting. `prepare` requests POST /api/jobs/{id}/prepare. [server/main.py](server/main.py) `prepare` checks the verified profile and prepares the requested package.
3. For a single document, [web/src/Editors.tsx](web/src/Editors.tsx) `Studio` uses the generate route. [server/main.py](server/main.py) `draft` calls [server/workflow.py](server/workflow.py) `generate`.
4. Both paths use [server/materials.py](server/materials.py) `compose`. Its `ordered` helper uses [server/ai.py](server/ai.py) `rank` and [server/semantic.py](server/semantic.py) `encode` to prioritize relevant resume passages. Model2Vec compares text.
5. When enabled, [server/writer.py](server/writer.py) `write` requests local model prose and checks it. [server/tailoring.py](server/tailoring.py) `suggest` proposes bullet edits. [server/letter.py](server/letter.py) `letter` and [web/src/letter.ts](web/src/letter.ts) share [server/letter.json](server/letter.json). Topic rows contain a posting pattern, evidence pattern, reason for interest, and proposed action. Shared source names, audience patterns and measures inform the opening and the choice of achievements. Both templates rank evidence against shared duty patterns and select at most two distinct examples. The third paragraph closes the letter. On a missed template match or explicit letter retry, `select_work` asks Ollama for IDs among verified work and project excerpts. Only selected examples reach the writing prompt. The validator checks citations, the opening and the three-paragraph structure. `ready_models` in [server/ai.py](server/ai.py) can restart an offline Windows service through `start_service` before model verification. A failed explicit retry exits before saving. Both template writers look for a unique employer heading and retain the selected original excerpts for review. `WritingStatus` displays the recorded method and safe failure reason. The header and Settings use the version from [web/package.json](web/package.json).
6. [server/workflow.py](server/workflow.py) `save_draft` records the result against the job. Review it in [web/src/Editors.tsx](web/src/Editors.tsx) `PackageReview` before using it.

### Review local writing

1. [server/materials.py](server/materials.py) `default_tone` supplies the package preference. [server/writer.py](server/writer.py) `evidence` includes verified achievements. `refine` uses a second local request after validation and preserves the first draft on failed checks. [server/workflow.py](server/workflow.py) `save_draft` stores the method, elapsed time and review result with the revision.
2. [web/src/DraftReview.tsx](web/src/DraftReview.tsx) compares the editor text with supported skills. POST /api/jobs/{id}/paragraph calls [server/main.py](server/main.py) `suggest_paragraph` to return one checked alternative. Accepting it changes only the editor until the user saves.

## Edit, export and track an application

1. [server/main.py](server/main.py) `revise` handles saved edits. Studio applies bullet choices directly to the editable text and compares saved lines to suggestions after approval so exports and the confirmation agree. [web/src/JobTools.tsx](web/src/JobTools.tsx) `DocumentHistory` sends one or more selected versions to DELETE /api/documents. The desktop handler `remove_document` calls `delete_version` in one transaction. [web/src/browserStore.ts](web/src/browserStore.ts) commits the browser selection in one write.
2. [server/main.py](server/main.py) `output` handles GET /api/jobs/{id}/export. [server/export.py](server/export.py) `export` chooses the format. Master-style resumes use [server/master.py](server/master.py) `render`.
3. [web/src/MasterPreview.tsx](web/src/MasterPreview.tsx) uses [web/src/masterLayout.ts](web/src/masterLayout.ts) `masterLayout` for the preview. Both layout implementations read [server/resume_style.json](server/resume_style.json).
4. [server/main.py](server/main.py) `edit` sends application changes to [server/workflow.py](server/workflow.py) `change`. Marking a job applied records the status locally. You submit the actual application yourself.
5. [web/src/JobBatch.tsx](web/src/JobBatch.tsx) collects checked jobs and sends POST /api/job-status. [server/main.py](server/main.py) `update_statuses` verifies the selected versions and calls `change` for each transition in one transaction. [web/src/browserStore.ts](web/src/browserStore.ts) handles the same request with one browser write.
6. [web/src/useNotices.ts](web/src/useNotices.ts) tracks viewed reviews and dismissed reminders in local browser storage. [web/src/main.tsx](web/src/main.tsx) uses unread events for the bell and job statuses for the queue.

## Review answers and use Firefox

1. [web/src/Editors.tsx](web/src/Editors.tsx) `Answers` sends questions to POST /api/screen. [server/main.py](server/main.py) `screen` uses [server/screening.py](server/screening.py) `draft`. The review route handles user decisions.
2. [extension/manifest.json](extension/manifest.json) registers the popup and sidebar. [server/main.py](server/main.py) `pair` connects the assistant to the desktop. The popup calls `checkConnection` with the saved or pasted key. [extension/bridge.js](extension/bridge.js) `api` talks to localhost on port 3000. Desktop `protect` answers the Firefox preflight on /api/ext/ and checks the key on the actual request. `extension_status` reports pairing, autofill mode and verification without profile contents. Only a successful response lets the popup store a replacement key. The sidebar reuses the same connection.
3. [extension/popup.js](extension/popup.js) `capture` asks [extension/content.js](extension/content.js) `pageInfo` for the posting. [extension/sidebar.js](extension/sidebar.js) `watch` tracks changes during multi-step forms. `showJobs` filters the saved list locally and changing the filter clears prior field selections.
4. [extension/content.js](extension/content.js) `scan` identifies controls. [extension/mapping.js](extension/mapping.js) `suggest` proposes profile values. Review them before `apply` fills the approved controls. Sensitive decisions and submission stay with you.

## Handle closed jobs and protect records

1. [server/expiration.py](server/expiration.py) `observe` uses complete board snapshots to track disappearances. A missing result on a paginated search alone cannot prove a closure.
2. [server/expiration.py](server/expiration.py) `availability` evaluates dates and observations. [web/src/PostingAge.tsx](web/src/PostingAge.tsx) `oldPostingAge` separately drives the one-week indicator.
3. [web/src/ExpirationControls.tsx](web/src/ExpirationControls.tsx) `clean` previews cleanup. [server/expiration.py](server/expiration.py) `cleanup` checks eligibility and [server/job_management.py](server/job_management.py) `removable` protects work.
4. [server/paths.py](server/paths.py) sets the default data directory. [server/db.py](server/db.py) stores jobs, profiles, originals and other records by kind in data/jobforge.db. Stop JobForge before copying the data folder for a backup.

## Follow the standalone browser version

1. [web/src/api.ts](web/src/api.ts) `request` checks the build mode. The standalone site calls [web/src/browserStore.ts](web/src/browserStore.ts) `localRequest` instead of sending a request to Windows.
2. [web/src/browserStore.ts](web/src/browserStore.ts) `loadWorkspace` initializes browser data. `record` uses IndexedDB in that browser. This storage is independent of the desktop database.
3. [web/src/publicFeeds.ts](web/src/publicFeeds.ts) `pullBoards` reads browser-accessible sources. [web/src/localMatch.ts](web/src/localMatch.ts) `report` and `compose` handle local scoring and drafting.
4. [web/src/browserFiles.ts](web/src/browserFiles.ts) `readResume` and `exportDraft` handle files locally. Desktop features such as the tray, system keyring and background scheduler belong to the Windows process.
