# JobForge

A personal, single-user IT job search and application workspace. Start with verified information, review the suggestions and submit applications yourself. No employer submission or email service is connected.

[Follow the application workflows](WORKFLOW.md) or open **WORKFLOW.html** from the project folder to search the file index, direct calls and desktop API routes. Run `python scripts/workflow_map.py` to refresh the offline guide from the staged file list and current source.

## Recover missing descriptions in 1.37.0

- Start JobForge and open **Source Analytics → Check descriptions**. Filter by website to see saved jobs with a raw score above 75% and signs of incomplete text. This list excludes Adzuna. It includes scores based only on preferences. Raw percentages are diagnostic and do not establish qualification.
- In a flagged job, **Check public posting** requests one public listing from a supported JobLeads, Talents by Vaia, beBee or New York or South Carolina Professional Group link. Site access rules and cooldowns apply. LinkedIn uses the Firefox option only.
- In Firefox, reload the updated extension under **about:debugging → This Firefox**. For a new temporary install choose **Load Temporary Add-on** and select **extension/manifest.json**. Pair with the desktop under **Browser Extension**. In the toolbar popup expand **Automatic description updates**, choose **Enable common sites** or **Enable this site** and approve the site access prompt. This option starts off. **Turn off updates** stops the checks. Site permissions can be removed separately in Firefox.
- Open a saved posting in a regular Firefox tab with JobForge running. A check mark on the icon means the description was updated. Expand delayed content and use **Recheck this page** if necessary. Refresh JobForge to see updated matches. Open the update details to compare the original text. Review earlier drafts separately.
- Both recovery methods avoid paid search requests and preserve user edits. A unique supported HTTPS job link and matching content are required. New listings, manually entered records, submitted applications, ambiguous duplicates and unrelated application forms are skipped. JobForge cannot recover details the site withholds. False positives and missed excerpts are possible.
- **Check description** replaces the definitive match for a flagged job. Automatic and batch preparation skip it. A score based only on salary or location also stays out of recommendations. Existing jobs are reassessed when the catalog reloads. No search reset is needed.

## Source controls and private match review in 1.36.0

- **Source Analytics → Private jobs with a raw score of 100% by website** counts all stored private records before filters or grouping. Select a domain to inspect each job and its scored criteria. The domain comes from the application link and may differ from the publisher. A short description is a review signal. The warning beside a perfect score identifies missing evidence without changing your weights or scores.
- JSearch now requests a USAJOBS publisher exclusion and skips recognized federal announcements returned anyway. Older JSearch positions start fresh once because the query parameters changed. Credits and usage limits stay in place. Old summaries remain available. When duplicate grouping is on, an exact official announcement URL number links a prior JSearch copy to its USAJOBS record.
- For a one-time federal search, select **Federal Jobs → All five IT series → Search USAJOBS**. For automatic searches, open **Job Source Settings → Add all five USAJOBS IT series**, enable USAJOBS and automatic refresh, confirm your credentials and save settings. Only configured series are scheduled. Federal feeds use the official full-field API. Individual agencies can omit sections.
- If Adzuna public pages return HTTP 403, uncheck **Settings → Job Management → Automatic sources → Include Adzuna public pages**. That switch saves immediately and keeps independent employer and local checks available. To pause the separate search API, disable Adzuna in Job Source Settings and save. Neither action cancels a subscription or deletes listings.

## Job quality and recommendations in 1.35.0

- **Recommended Jobs → Edit recommendation area** sets your home city and state or ZIP, approximate radius, additional cities, and remote preference. If the home city is blank, a saved home state can supply the area. Hybrid jobs need a local match. Jobs with no usable location stay searchable. Top matches and automatic document preparation follow the same area rule. Feed collection remains independent.
- Job details show evidence for oral and written communication, installation, configuration and support. Each component needs its own support. A paraphrase can earn up to 85% evidence credit. The estimate cannot establish federal eligibility, duration or grade equivalence.
- **Missing core evidence** means a recognized specialty in a role title or mandatory qualification lacks supporting evidence. JobForge caps the estimate at 25% and excludes it from recommendations. This is a conservative review rule. Check the original, especially for alternative technologies.
- An upgrade moves identifiable JSearch USAJobs imports to Federal Jobs. The source still identifies JSearch. Previously edited sectors are preserved. Agency or contractor names alone are insufficient for reclassification.
- JSearch highlights, additional Lever sections and supported public postings can supply more than the introductory text. A later feed match can extend an unchanged JSearch or Lever description. In Firefox, reload the assistant and refresh the posting tab. For a full capture, leave text unselected. Selections over 30 characters still take precedence.
- Public Ashby board checks now accept up to 16 MB. Adzuna HTTP 403 responses still pause that site. A higher hourly limit cannot recover inaccessible pages. Saved listing comparisons and supported public sources continue when available. No new paid lookups are required.

## Resume imports in 1.34.0

New uploads recognize more headings, including spaced letters, split headings and inline labels. JobForge reads Word tables in document order and separates common two-column layouts with distinct headings. Check the extracted text against your original, especially for combined sections and unusual columns. Image-only PDFs need text recognition before import.

To correct an older import, open **Master Resume → Re-read original resume**. Compare the suggested sections, check only those you want to replace and click **Apply selected sections**. The button appears for a draft linked to a saved original. Otherwise, upload the source file. Review **Text to review** for lines that need to be copied to a field.

If you change employment or education on Windows, check **Firefox autofill records → Rebuild from resume text**. Review any proposed replacements. Verify the facts and click **Save verified version** to use the changes for matching and new drafts. Previous versions and original files remain available.

## Windows desktop update 1.33.0

**Before upgrading**, stop JobForge and copy the whole data folder somewhere private. Pull main in GitHub Desktop, run START_JOBFORGE.bat and let the first launch build the local index. Existing job IDs, files, notes, approvals and applications stay in place. For rollback, use the older release with the pre-upgrade data copy.

### Faster refreshes

A larger library loads in pages of 250. The first load still retrieves all jobs for local search. Later refreshes request changes only. A new profile, scoring preferences, expiration rules or a new day can cause a full refresh. JobForge stores a bounded match cache in memory. The new database index is local. No search credits are used to rebuild it.

### Reviewing duplicate listings and pay

- In **Private Jobs** and **Federal Jobs**, **Group duplicate listings** is on by default. Turn it off to view individually stored records. JobForge prefers full descriptions and employer boards among matching results. Open job details and expand the listing count to see other source links. Alternate links recorded during imports stay under their saved job. Older discarded copies can reappear when a feed returns them again.
- **Possible repost** flags a posting date that moved forward at least seven days or a similar saved opening with an earlier date. New IDs from one provider stay separate. Dates and reused descriptions can be misleading. Check the requisition and your application history.
- Annual filters, pay sorting and salary matching use annualized estimates for recognizable US dollar ranges. The displayed source amount stays intact. Full-time assumptions use 2,080 hours, 260 days, 52 weeks, 26 two-week periods or 12 months per year. Check part-time hours, unpaid leave and contract duration yourself.
- In **Source Analytics**, compare openings, description coverage, threshold matches and application outcomes. The earliest retained source gets credit for a group. A full label requires nonempty text without a known partial flag and cannot guarantee that every requirement was supplied. Interview rates use recorded interviews divided by applied jobs.
- Optional monthly prices and currencies provide cost estimates over the last 31 days. Clearing a price disables that estimate. Prices never change a subscription. Local reservations can include tests and failures. Search yield tracks eligible IT postings checked after provider batch deduplication. New keyword and repeat counts start with this update. The first importing search gets credit. Older attribution cannot be reconstructed.

### Match evidence and local writing

- Job details show inferred skills and their supporting excerpts. They affect the estimate without editing your master resume. Explicit product coverage stays directional. Roles with complete month dates can support a private single-skill duration check. It counts overlapping months once, excludes ambiguous requirements and never establishes grade eligibility. Role length can overstate time actually using a skill.
- Add separate examples in **Master Resume → Achievement library** and save a verified version. Include real actions and outcomes only. New summaries and letters can use those examples without appending a new section to your master layout.
- In **Settings → Workflow → Document writing**, choose a default letter style. Automatic uses Professional for private jobs and Formal federal for federal jobs. A studio override takes precedence. Formal federal includes the announcement reference. Existing drafts retain their style.
- **Second Ollama editing pass** starts enabled. With a configured local model, this adds one model request to refine a checked summary or three-paragraph letter. If the edit fails checks, JobForge keeps the first valid version. Conservative resumes keep their original wording. Model checks cannot establish every claim. Review the evidence, employer and scope before approving.
- In the studio, expand **Writing review** to check word count, repeated openings and literal skill coverage. For a current letter with a local model, choose a paragraph and **Suggest with Ollama**. Inspect the evidence, choose **Use in editor**, then **Save draft**. The other paragraphs and signature stay in place. The suggestion by itself does not alter the saved letter.

## Browser workspace

The private site stores files, profile versions, jobs and drafts in IndexedDB on this device. Use a trusted browser profile. Site storage can be erased by the browser. There is no sync with Windows or other devices. In **Settings** you can export a JSON record of the workspace without original files, download the Windows package or erase browser data. Keep copies of your originals and exports. Browser data and exports contain personal information.

Start with **Master Resume** to verify your information. The site lets you filter saved jobs, open an external search on USAJOBS or Indeed and use **Add job** to paste an announcement. Use **Private Jobs → Refresh feeds** to import IT postings from Okta, Zscaler and SentinelOne (Greenhouse), Palantir (Lever), Vanta (Ashby) and Arista Networks (SmartRecruiters). Your browser requests those public feeds directly without sending your resume or local filters. Scheduling, additional sources, optional Ollama, pairing and the answer library are Windows features. Only search terms and location selections go to a search site when you open its link.

## Bulk job status and the notification bell

In **Application Queue**, use **Select partial** to replace your selection with incomplete Adzuna jobs in the current results, including those beyond Show more. Choose **Discovered** to return them to discovery and clear their Saved bookmarks. Choose **Archived** to remove them from the queue while preserving their current bookmarks. Select **Update status**, review the affected jobs and confirm. Drafts, original job records and submitted copies stay intact.

You can also check jobs individually, select the rows shown, or select all filtered results. Each list has its own selection. Narrowing the filters removes hidden jobs from that selection. The same controls are available in Overview, Private Jobs, Federal Jobs, the federal shortlist preview, Recommended Jobs, both tracker layouts, search, notifications and the job pickers. **Applied** records an application you already submitted and saves a snapshot. It never sends an application.

Open job details to mark a Ready for review alert as read. In the bell, **Clear all** dismisses current reviews and due reminders without changing job status or follow-up dates. New review transitions and newly due dates can alert you again. Read state stays in the current browser profile. The queue count still reflects job status. Windows notifications about new imports have separate settings.

## Searching for IT jobs

- Choose **Federal Jobs** for agency postings. You can filter by occupational series, GS grade, annual pay, appointment, schedule, travel ceiling, relocation, telework, specialty and location. **Generate shortlist** ranks new postings that meet your filters and match threshold. Adjust the minimum and number of jobs, review the candidates and save them to your shortlist and queue. Check the hiring path and specialized experience before applying. A score cannot confirm eligibility.
- Choose **Private Jobs** for employment type, IT specialty, pay, workplace, experience, location and mileage. Distances are estimates from US ZIP coordinates. Use a ZIP or city and two-letter state. Nationwide remote jobs without a city are excluded from a radius. The first stated minimum years of experience maps to entry below 2, junior from 2, mid-level from 4, senior from 6 and expert from 8. You can correct inferred levels.
- Pay filters require an overlapping annual range. A $75k minimum may include a posting whose range starts below $75k and ends above it. Unknown fields generally drop out when filtered. Telework N/A includes unlisted values. Filters are independent per menu and persist in the tab until reset.

## Local AI skill review and startup in 1.15.0

In the Windows app select an installed local Ollama model under **Settings → AI Model Settings**. Open **Master Resume → Local AI skill review → Review skills with Ollama**. The review uses the current resume editor, so you can run it after an upload or on a previously saved profile. It runs on demand. Keep the page open while it works.

JobForge checks for additional IT, transferable and federal competencies from a predefined list. Each suggestion has a model explanation and one or two excerpts taken directly from the input. Check the source and interpretation. Use **Add skill to draft**, **Edit** to adjust the skill name, or **Reject** to dismiss it for this review. The unsaved skills banner tracks additions. Select **Go to verification**, check the verification box and select **Save verified version** to update your profile and matches. Unsaved suggestions disappear on reload. An accepted skill does not establish eligibility, grade, duration or proficiency.

Review uses the configured loopback Ollama service and shares the local generation queue. It processes up to eight groups of resume excerpts and reports the number reviewed. Large resumes may be only partially covered. Built-in skill suggestions remain available if Ollama is offline and in the standalone browser workspace.

A moving bar and JobForge logo indicate that the workspace is opening. The bar shows activity without estimating a percentage. Reduced-motion preferences disable animation.

## Clearance filtering and skill review in 1.14.0

**Hide jobs requiring active clearance** appears next to **US only** on Overview, Recommended Jobs, Private Jobs and Federal Jobs. It starts enabled and remembers your choice in this browser. It also applies to the quick search. It leaves imports, new-job alerts and Application Tracker unchanged. Save the filters on Recommended Jobs to apply them to automatic preparation. Jobs offering a path to obtain clearance or listing it only as a preference should stay visible. Wording varies, especially in excerpts. Toggle the filter off to double-check and verify the original posting.

**Confirm eligibility** has no direct effect on your score. A separate qualification in the scored evidence can still affect the result. Verify the hiring path, citizenship and security requirements yourself.

**Master Resume → Suggested skills** shows evidence from your work history and projects. Review each example, choose Add for relevant skills and save a verified version. Suggestions carry no points until verified. Matching recognizes specific verified skills that cover a general requirement, such as OpenVPN for VPN. The reverse does not establish experience with a particular product. Existing profiles do not need to be uploaded again.

## Match review and job expiration in 1.13.0

Open **Recommended Jobs → Why are my matches low?** to see scored openings below your saved threshold. Choose Private or Federal to compare them. The analysis follows current filters and excludes completed or archived applications and unscored jobs. Select a row for an example. Each point figure is the average shortfall from 100 across below-threshold jobs, using the weights of the criteria each posting supplies. Skill and review counts count each job once per item. Review checks can change an Apply suggestion to Review. They carry no direct point deduction. A requirement mentioned in a check can also be scored separately. Verify eligibility and clearance yourself.

The US-only filter recognizes imported Adzuna US feed links with a numeric posting ID and a missing country, including city and county labels. It respects explicit country values and manual corrections. This display rule does not change stored locations or infer a state.

JobForge recalculates reports when you load your jobs. Common headings and administrative instructions are excluded from evidence scoring. Duplicate checks and benefits-only eligibility alerts are suppressed. Original posting text remains available. This is a text comparison. It cannot establish equivalence of duties or eligibility. Add only verified skills and relevant examples to your master resume.

**Back up the data folder while JobForge is stopped before upgrading. Automatic cleanup is enabled by default.** In **Settings → Job expiration**, change the time limits, disable automatic removal, hide possibly expired jobs or preview a manual cleanup. Save any changes before previewing. Cleanup permanently removes only untouched imports. Saved jobs, manual entries, edits, notes, application history and linked documents are protected. API usage and search progress are preserved.

- The **Availability** filter normally shows active and possibly expired jobs. Choose Expired to see retained closures. Application Tracker includes retained records.
- A closing date keeps the posting active through that day. A confirmed closure becomes eligible for cleanup after 30 days. Two complete refreshes of the same employer board without the listing confirm delisting. A returning listing clears the missing status. An incomplete or failed refresh cannot establish absence. Missing search results on USAJOBS, JSearch or Adzuna never prove closure.
- Without a confirmed date or delisting, the default warning starts on day 31 and estimated removal on day 61. The age uses the posting date or import date and restarts when an employer board confirms the listing. For earlier employer imports the import date counts as a confirmation. A single missed board refresh waits for a second check.
- Windows checks at startup, daily while running and after searches. The private browser workspace checks when loaded and after feed refreshes. No extra feed requests are made for cleanup.

## Settings and documents in 1.12.0

Use the **Settings** gear at the top right. The **System** group appears at the top of the sidebar while you’re in Settings or one of its subpages. On a small screen, use the menu button to open the sidebar. You can still reach Settings from the profile or storage indicator.

In **Recommended Jobs**, change **Minimum match (%)** to a whole number from 0 to 100 and select **Save threshold**. The saved value also controls Top matches and supplies the initial federal shortlist minimum. In the Windows app it affects automatic drafting in Semi-autonomous and Advanced assisted modes. It does not change which jobs the feeds import.

In **Document History**, check individual documents or use **Select this page**. Selections carry across pages and clear when you change filters. Choose **Delete selected**, review the list and confirm. If a selected version has changed, the whole deletion is canceled. The trash icon still removes one document. Removing the current draft also removes it from the studio and application package. Previous versions stay read-only. You can prepare missing documents again from the job. Submitted snapshots, other versions and exported files stay intact. Removal cannot be undone.

## First start on Windows 11

**GitHub Desktop updates from 1.16.0 onward** — Stop JobForge, wait for the tray icon to disappear and back up the data folder. Select **main → Pull origin** in GitHub Desktop. Open JobForge again from this checkout. If your previous setup stopped at the Node.js message, run **START_JOBFORGE.bat** from the clone to finish setup and refresh the shortcuts. Keep using the same folder. A shortcut from a separate ZIP installation still points at that installation.

After the first upgrade, the launcher checks requirements.txt before importing the server. A missing or changed fingerprint triggers a windowless pip install inside the local virtual environment. The first launch after this change may take longer. Subsequent launches skip pip when the file is unchanged. Internet access may be required for new dependencies. If installation fails, check **.venv/dependency-update.log** and relaunch to retry. A retry does not undo package changes made by pip. Database migrations run at server startup. For a manual repair, stop the app and run SETUP_JOBFORGE.ps1.

**Updating a ZIP installation?** Stop JobForge and back up the entire **data** folder as described under Privacy below. Extract the new release into a separate folder and copy the backed-up **data** folder next to **START_JOBFORGE.bat** before starting. Keep the old installation until you verify your records.

1. Extract the entire ZIP to a private writable folder, outside OneDrive or another synced folder. Keep the folder and database on a BitLocker-protected drive. Do not run from inside a ZIP.
2. Double-click **START_JOBFORGE.bat**. On first launch it runs **SETUP_JOBFORGE.ps1**. Setup uses your installed Python 3.11+ launcher or tries a per-user Python 3.12 installation with winget. Internet access is needed for dependencies. Both the main branch and release ZIP include the compiled interface. Node.js and npm are only needed for frontend development. Python 3.12 x64 and Node 24 are the development targets.
3. If Ollama is missing and Windows Package Manager is available, type **Y** when prompted to install it. The launcher starts Ollama if needed and downloads Qwen 2.5 7B once (about 4.7 GB) unless a model is already selected. Keep the window open through the download. If setup fails, you can use the built-in tools and retry through AI Model Settings or by running setup again.
4. Wait for the setup window to close and your default browser to open [JobForge](http://localhost:3000). Windows uses the browser assigned to HTTP under **Settings → Apps → Default apps**. Setup creates a **JobForge** shortcut in the Start menu and another in the extracted folder.
5. For future launches, open **JobForge** from the Start menu or use the folder shortcut. These shortcuts use Windows' windowless Python launcher. The legacy batch files still invoke the Windows console and can flash a window.

### Windows background mode in 1.8.0

- Setup builds and checks a local **JobForge.exe** with the Windows .NET Framework compiler. The server and tray run inside this process. Look for **JobForge** in Task Manager or **JobForge.exe** under Details. Python remains installed for setup and the app runtime. If the compiler or runtime check fails, setup warns you and uses the existing windowless Python launcher. Stop the app and run **SETUP_JOBFORGE.ps1** again to retry.
- JobForge starts quietly in the system tray when you sign in to your Windows account. Sign-in launch uses the current user's Startup folder and leaves the browser closed. Change **Start JobForge with Windows** under **Settings** by clicking your profile at the bottom left. The change applies immediately. If Windows has disabled the entry in Startup Apps, enable it there too.
- **Close the JobForge tab** to leave the local server and scheduled searches running. The launcher and tray use your current default browser each time. The optional Firefox Assistant still runs in Firefox. Click the JobForge tray icon near the clock to reopen the app. Check the hidden icons menu if necessary. Launching the shortcut again also reopens your existing instance.
- **Stop JobForge** after saving edits in all tabs. Click the power icon in the upper right and confirm, or right-click the tray icon and open **Stop JobForge → Yes, stop after active work finishes**. Select **No, keep running** or dismiss the menu to cancel. Version 1.10.1 replaces the separate Windows Yes/No popup with these menu choices. The server finishes active requests and scheduled work before exiting. Long searches and downloads can take several minutes. Wait for the tray icon to disappear before moving files or upgrading. Close any remaining JobForge tabs yourself. Ollama and other browser tabs stay open.
- **STOP_JOBFORGE.bat** in the current installation folder requests an orderly shutdown even if an older tray confirmation is stuck. Stopping pauses searches until the next launch. It preserves the automatic sign-in preference. No searches run while your PC is off or asleep. After a missed interval, the scheduler checks for one catch-up run within about 30 seconds of server startup.
- To uninstall, turn off **Start JobForge with Windows**, stop JobForge and back up **data**. Remove the JobForge shortcut from your Start menu and remove the extracted folder when ready. If you move the app, rerun setup to repair shortcut paths. For a custom data directory, set **JOBFORGE_DATA** at Windows user level so the shortcuts use it too.

For manual setup, open PowerShell in the extracted folder and run the following command after inspecting the script. This uses a per-process execution policy.

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\SETUP_JOBFORGE.ps1

### Windows notifications in 1.9.0

Click your profile at the bottom left and open **Settings → Windows notifications**. All three boxes start checked. Choose **Private jobs** and **Federal jobs** separately, or turn off **Notify me about new jobs** to mute both while keeping your choices. Select **Save settings**. These preferences only change alerts. JobForge continues to collect jobs on your existing schedule.

The Windows tray sends one summary after each manual or scheduled refresh that imports new jobs in an enabled category. For example, **JobForge · 12 new jobs** shows **Private 9 · Federal 3**. Muted categories are excluded from the total. Duplicate listings and updates to jobs already in your workspace do not trigger an alert. Counts reflect new imports before display filters. Only counts and category labels appear in Windows.

You can close the browser tab and leave JobForge running in the tray. If alerts are missing, check **Activity Logs** for new imports and **Windows Settings → System → Notifications** for banner permissions and Do not disturb.

## Adzuna description queue in 1.18.0

Open **Settings → Job Management** in the Windows app. Employer checks start automatically while JobForge is running, including for existing eligible Adzuna jobs. **Pause employer checks** persists across restarts. Scheduled job searches, local comparisons and automatic drafting have separate controls.

### Adzuna description enrichment in 1.26.0

- **Enrich all incomplete jobs** wakes the durable queue and runs local comparison if enabled. **Enrich Adzuna jobs** runs a local-only comparison on demand. Existing partial listings qualify without reimporting. The panel shows totals, reviewable alternatives, verified feeds and recent usage.
- In **Settings → Job Management → Adzuna description enrichment**, set **Background checks per hour** to a whole number from 1 to 1,000 and click **Save hourly limit**. Version 1.24.1 defaults to 360 on new and upgraded installations. The queue adjusts its timing automatically, starting up to 12 jobs every two minutes at 360 with up to three simultaneous checks. Earlier checks still count for 60 minutes. Lowering the limit below current usage pauses new checks until space opens. Requests to each site are serialized and paced. Temporary network and server errors retry after at least one hour. JobForge honors longer Retry-After delays. **Retry failed jobs** reopens exhausted items after the third cooldown.
- Select **Retry scheduled** or a reason to see affected jobs, attempted sources, attempts and timing. Restricted and missing pages wait for another source. Uncertain matches need review. Earlier checks may lack a recorded reason or HTTP status.
- The waiting count identifies jobs that depend entirely on an Adzuna public page. A 403 means the site denied access. Increasing the hourly limit cannot resolve it. With discovery enabled, additional employer board links from ordinary JSearch results can reveal other routes. Greenhouse enrichment checks a compact index before requesting matching details.
- Expand **Source health** to see how many jobs are ready or cooling down per site, remaining minutes and the last successful automatic enrichment recorded since 1.26.0. An idle host may still lack a usable listing. The worker prioritizes available employer routes and tries independent sources before falling back to eligible Adzuna pages. Jobs waiting solely on blocked sites share the site deadline.
- Discovery includes 16 candidate board routes and recognizes embedded Greenhouse links. Candidates are checked for matching employers only. A verified job match is required to learn a new feed. Live routes can change or deny access.
- Identical dated excerpts for the same employer, title, city and state can share a successful lookup when the donor confirms the same employer reference. Each copy is rechecked for edits and eligibility. A failed lookup applies only to the checked listing.
- Expand **Source performance** to compare checks and successful enrichments since upgrading. A single job can use multiple sources. Pausing, restarting and changing sources retain the hourly count.
- **Automatic sources** controls local comparison at startup and after private searches, official board checks, permitted public pages and discovery. Switches save immediately. Pausing the worker leaves ordinary feed refreshes and local comparisons independent.
- Public page checks use the Leidos, MV Transportation and Sedgwick indexes, candidate Workday sitemaps for Capital One, Mastercard, Walmart, Boeing and RTX and clean US Adzuna detail paths built from numeric posting IDs. JobForge checks robots rules and structured JobPosting data. It never opens affiliate links, forwards tracking parameters or signs in. A recognized redirect can identify an employer board without opening the destination. Sites receive requests from your computer for public posting IDs or board names. No resume or paid API credentials are sent.
- Supported links on saved listings or public posting pages can identify Greenhouse, Lever, Ashby and SmartRecruiters boards. An employer and job match with supporting evidence verifies a board for future private refreshes. Existing provider pauses still apply. Disabling discovery stops automatic inclusion of learned feeds without changing your configured list. New board searches use their normal IT filters.
- Coverage depends on accessible sources. Blocked pages, incompatible links, unavailable feeds, ambiguous openings and missing location evidence may leave descriptions partial. The SmartRecruiters background lookup checks the first 100 listings. A verified board's normal feed refresh uses standard pagination.
- **Review possible matches** groups identical excerpts and uncertain alternatives. Verify the employer and duties, then confirm only the locations that represent the same opening. You can paste a full description once for several postings.
- Existing drafts stay unchanged. A partial match can reach 100% on limited evidence. Incomplete Adzuna jobs stay out of automatic drafting. When the full description arrives, the background queue rechecks the new match score. Review the complete requirements and regenerate drafts as needed. Choose **Settings → Workflow → Autonomy → Assisted** and save to keep drafting on demand. Advanced Firefox assistance also requires Advanced assisted mode.

## Local Adzuna enrichment

On Windows, click the **Settings** gear at the top right and choose **Job Management → Enrich Adzuna jobs**. This checks existing Adzuna excerpts against JSearch, Greenhouse, Lever, Ashby and SmartRecruiters postings already stored on your computer. No API calls, credentials or credits are required for this check. When enabled, it also runs after manual and scheduled private feed refreshes, including results that would otherwise be discarded as duplicates. The searches themselves use your normal provider budgets.

JobForge compares the employer and job title, checks location, and looks for supporting evidence in requisition numbers, matching text and posting dates. Open an Adzuna job to see the result.

- **Full description** means JobForge found a substantially longer matching posting or you supplied the description. For an automatic match, the details show the source and original excerpt. Even a longer listing may omit requirements. Confirm the details with the employer.
- **Partial description** means the excerpt is still in use. A suitable longer listing may become available on a future refresh.
- **Needs review** means the match was uncertain or the longer text could not be processed. The description stays unchanged. You can still paste the full posting yourself.

An automatic match refreshes inferred fields and the match rating against your profile. It keeps the Adzuna link and ID, structured source fields, corrections, bookmarks, notes, drafts and application history. Manually entered jobs, user-edited descriptions, completed applications and archived postings are skipped. Previously discarded text cannot be recovered unless the listing appears again. There is no need to reset the database.

## Recommended job preparation in 1.24.0

On Windows open **Recommended Jobs → Document preparation**. Save the minimum match separately. Select a tailoring mode and daily job limit (default 10), check **Automatically prepare recommended jobs** and click **Save preparation settings**. Enabling from Manual or Assisted switches to Semi-autonomous. Existing Semi-autonomous and Advanced assisted installations start enabled on upgrade, including for older eligible jobs. Uncheck and save to stop unattended preparation.

- JobForge checks saved jobs on startup and after imports, profile updates, enrichment or other workspace changes. A verified resume, sufficient match score and an open, pre-application status are required. Incomplete Adzuna postings, submitted applications, expired listings and Skip recommendations are excluded.
- Automatic runs prioritize the highest scores and use the saved US and active-clearance exclusions (both initially on) and the preference to hide possibly expired listings. The location and clearance checks are estimates. Search text, bookmarks and temporary stage filters only narrow manual batches.
- **Prepare all eligible jobs** requests missing documents across all pages of the current filtered results after confirmation. This works even with automation off. Manual requests run first and bypass the automatic limit. They persist across restarts. Changing automation settings does not cancel explicit manual requests.
- One job counts once even when it needs both documents. The limit resets at local midnight. Pending and processing show current work. Completed and failed counts cover today’s background runs. Failed jobs can be retried manually. The worker revisits eligible automatic failures the next day.
- The worker saves missing documents from the same verified profile, leaves existing drafts unchanged and moves completed packages to **Ready for review**. The in-app bell and enabled Windows alerts report completion. Removing a current draft prevents automatic recreation for that job. Use explicit preparation to replace missing documents.
- Leave JobForge running in the tray. No extra paid searches are required. The worker uses the configured local model or template fallback. Always review both documents and submit applications yourself.

## Recommended Jobs and Adzuna in 1.10.3

**Recommended Jobs** ranks already imported private and federal positions against your master resume and available job details. It uses the same cutoff as **Top matches**. The default minimum is 75%. Change it directly on **Recommended Jobs** with **Minimum match (%) → Save threshold**. Partial and unconfirmed Adzuna listings stay in Private Jobs and are excluded from Recommended Jobs and Top matches until completed. Unscored, applied, archived, rejected and withdrawn jobs are excluded. US only, search, stage and Saved can narrow the list further. A job marked Review can still meet the score threshold. Check qualifications, dates and eligibility before applying. Changing the threshold does not limit feed imports.

Adzuna's US search API can truncate descriptions at 500 characters. Check the original posting before relying on a match score. In the Windows job details, click **Open listing via Adzuna**, copy the employer's full description, choose **Add full description**, paste it and select **Save and re-extract fields**. JobForge recalculates the match locally, retains the original excerpt, and keeps your saved corrections, notes and drafts. Existing drafts are not regenerated. A job that drops below the cutoff stays in **Private Jobs** and **Application Tracker**.

Click **Settings → Job Management → Re-evaluate all jobs** to recheck existing titles and stored text without spending search credits. Future imports separate contract type and hours, use structured location details where available and exclude predicted salary. Normal refreshes can fill missing source fields on unedited listings with the same Adzuna ID. Missing text cannot be recovered by local re-evaluation.

## Federal experience and qualification evidence in 1.10.2

**Federal Jobs → Experience** filters the level shown on each job card. JobForge looks for role seniority and general experience requirements. When only an advertised GS grade is available, JobForge labels its estimate and uses the lowest grade in a range. Its approximate bands are GS-1 through 7 for entry, 8 through 9 for junior, 10 through 11 for mid-level, 12 through 13 for senior and 14 through 15 for expert. These are search aids. Agencies determine eligibility, and a year of specialized service at a lower grade is a separate requirement. Check the qualification matrix and use **Review extracted fields** to correct the level.

The matrix keeps competency numbers with their text. **Missing evidence** groups unmet qualifications under one heading per category. Commas, semicolons and lists of grades stay together. Individual technical skills are still checked separately. Match scores and counts may change. To update previously extracted values, click the **Settings** gear at the top right, then **Re-evaluate all jobs**. This uses stored descriptions and preserves manual corrections.

## Reviewing stored jobs in 1.10.0

Open **Settings → Job Management** from your profile. To refresh a field after an extraction update, choose **Re-evaluate all jobs**. JobForge rechecks locally stored descriptions including IT specialty, experience level, appointment, travel, telework and relocation. It preserves your corrections and structured source values. **Re-evaluate missing fields** focuses on blanks, N/A and unknowns. Both refresh match ratings against your current profile without calling job providers. If a description lacks evidence, existing meaningful values remain. Unspecified travel still displays the default. Each pass reports how many jobs were checked, changed and skipped.

**Reset job database** previews how many jobs would be removed and kept. **Confirm reset** permanently removes untouched feed imports. JobForge retains saved or manually added jobs, edits, notes, application history, documents, answers, profiles and settings. On Windows it clears JSearch and Adzuna search progress and preserves credentials, credit usage and scheduling. The next manual or scheduled search starts over and can spend credits and rediscover old jobs. Back up your data first. The browser and Windows app keep separate workspaces.

In **Private Jobs** or **Federal Jobs**, check **Hide jobs over 1 week old**. Each search page remembers its own choice for the tab. Postings exactly seven days old and postings without a valid date stay visible. Use **Reset** on the search page to clear filters. Filtering leaves the Application Tracker and imports unchanged.

## Choosing a job and reopening documents in 1.6.0

Click the **sparkles** on a job card to tailor a resume, write a cover letter, save the job or generate a package. **Generate package** uses Balanced mode for missing documents and keeps saved drafts. When both documents exist, choose **Review package**.

Opening **Resume Studio** or **Cover Letter Studio** from the sidebar starts a fresh selection. Search by title, employer, location, announcement number, series or grade. Combine terms such as `2210 Denver`. Choose Federal or Private to narrow the results. **Suggested** lists saved and shortlisted positions first, then jobs with drafts, recently viewed jobs and the remaining postings. Pages show ten jobs. **Recently viewed** remembers up to 50 postings in the current tab until reload. Save edits before changing jobs or leaving a studio.

Use **Document History** to search by posting, document type or generation date. Open the current draft in its studio or read a previous version. Older records without a generation date use their saved date. Windows includes existing revisions. Browser history starts with drafts present at upgrade and cannot recover versions overwritten before this release.

## Resume formatting

**Master** is the default for new private and federal resumes, including application packages. In **Resume Studio**, choose **Formatting → Master** and open **Preview formatted resume**. Select **Save draft** to apply the style to existing draft text without regenerating it. Review before approval. Modern and Classic remain available. Cover letters keep their own formatting.

The Master template uses a centered contact line followed directly by the professional summary on private resumes, navy section rules, bold job and degree titles, italic dates, indented bullets and a numbered footer. Keep the generated section headings on separate lines. Use `Title | Employer`, a date line, and one bullet per line. Separate projects with a blank line. Review automatically grouped skills. PDF uses embedded Carlito fonts. Editable Word documents use Calibri and may reflow if fonts differ. Plain text retains the draft without styling. The template adjusts spacing before asking you to shorten an overlong draft. No content is omitted to meet a page limit.

## First application

- Open **Master Resume**, import a text-based PDF, DOCX or UTF-8 TXT and review each field. Put a job header above its duties, use one "- " bullet per line, and leave a blank line between employers. Enter projects on separate lines. Verify the content and save a version. Original uploads remain available even if the parsed version is discarded.
- Use **Add job** to paste the description and supply its title, employer and application URL. Expand the extra fields to specify mandatory and preferred criteria. Check the posting after import. **Review extracted fields** lets you correct the information while preserving the original.
- Open **Job Source Settings** to manage automatic imports. New installations check six public boards every 12 hours while running. Upgrading the original three-board starter list adds Palantir, Vanta and Arista Networks. Custom lists, paused providers and your existing schedule are preserved. To include the new boards in a custom list, select **Add all six starter boards** and **Save settings**. Check that each desired provider is enabled. You can pause the schedule or change sources. For automated discovery enter one provider and public board slug per line. Examples of syntax include `Greenhouse stripe`, `Lever companyslug`, `Ashby companyslug`, `SmartRecruiters AristaNetworks` and `USAJOBS 2210`. Replace sample slugs with the board from the employer's public posting. USAJOBS requires an API key and email saved through Windows Credential Manager. Use **Private Jobs → Refresh feeds** or **Federal Jobs → Search USAJOBS**. Manual sector searches import IT roles and apply the visible filters. Neither manual nor scheduled IT collection requires a resume. Search results default to newest first. Matching and optional shortlisting are separate. Refresh adds new postings and preserves saved jobs, including postings that later close. Verify the original before applying. Federal search uses your configured USAJOBS series or defaults to 2210. Enter a four-digit series to override it. Empty results can mean the board has no matching roles.
- Review matches, missing evidence and potential disqualifiers. Adjust weights by selecting your profile at the bottom of the sidebar. Check **Skills for matching** on your master resume and remove unsupported suggestions before verification. Bookmark jobs to shortlist. Open a posting and select **Generate Application Package** to prepare a resume and cover letter together. The template follows the sector. **Review cover letter** switches documents for the same posting. **Prepare missing documents** keeps a saved document and creates the missing one. Full regeneration asks before replacing edits and clearing approvals. Expand both previews in the package and check the approval count. The checks compare profile versions and look for expected contact and job details in the saved text. Confirm dates, responsibilities, and other claims yourself. Use the individual studios for more control. Compare the resume, review the letter and save edits before export. Regeneration replaces the current draft. Prior revisions are included in backup exports.
- In **Federal Jobs**, refresh feeds to update previously saved USAJOBS announcements that still appear in search results. Expand **Posting · USAJOBS** for duties, requirements, qualifications, education and evaluation text when supplied. The application panel keeps submission instructions and documents separate. **Email application** and **Direct application** flag likely special instructions. Verify the method, address, subject line, deadlines and attachments on the original announcement. An absent badge does not establish that online submission is available. JobForge sends nothing.
- For federal posts, verify the current [USAJOBS resume instructions](https://usajobshelp.opm.gov/hc/en-us/articles/52839989720851-How-do-I-write-a-resume-for-a-federal-job) and your announcement. Choose Federal resume in the studio. Include dates and hours per week for each role and agency-specific details in the profile. The two-page cap is enforced on the local layout. Inspect the actual rendered file, especially after editing in Word.
- On Windows, open **Screening questions** from a package or choose **Answer Library**. Add up to 30 questions, choose the job and set any word and character caps. **Draft unanswered questions** reuses matching approved answers, salary or availability, or calls your local Ollama model. **Generate new answer** requests a fresh draft. Auto chooses STAR for behavioral prompts. Direct produces short prose. STAR requests situation, task, action and result from one work or project example. When a result clause is recognized, JobForge preserves its wording. Unsupported output may leave the field blank with excerpts for manual writing. Review each response, select the ones to keep and use **Approve & save**. Check names and facts even on reused answers. Handle sensitive questions directly on the employer page. Select saved answers in **Application review** and submit manually. Set **Applied** only after submission. Record follow-ups and interview notes. The bell shows due follow-ups and applications ready for review.

## Optional search APIs on Windows

1. Open **Job Source Settings**. You can pause individual board providers while retaining their configured boards. Federal searches use the official USAJOBS key and account email. Public employer boards use the slugs listed above.
2. For JSearch, register directly at [OpenWeb Ninja](https://www.openwebninja.com/api/jsearch) and enter that service’s API key. The direct endpoint uses its own credentials. Google for Jobs coverage may include LinkedIn, Indeed, Glassdoor or ZipRecruiter and varies by location and listing. For [Adzuna](https://developer.adzuna.com/overview), enter an app ID and app key. Choose **Save credentials** on each card. Windows Credential Manager stores secrets separately from workspace backups.
3. Check **Include** for the desired providers and click **Save settings**. In **Private Jobs**, enter a keyword and location and press **Refresh feeds**. Blank inputs use the saved defaults. **Prioritize today’s JSearch postings** starts on. JSearch requests up to five recent pages at a time, then uses remaining credits for one all-dates request. [OpenWeb Ninja](https://openwebninja.s3.us-east-1.amazonaws.com/portal/openapi/jsearch.yaml) allows up to ten jobs per page and charges one credit per page returned. The five-page default requests up to 50 jobs. To request up to 200, select 20 JSearch pages and ensure at least 20 credits remain under both limits and your provider plan. [Adzuna](https://developer.adzuna.com/activedocs) uses a separate results-per-request setting, initially 50. JobForge accepts 1–500 as a local setting. The API can return fewer or reject larger values. Turn off recent priority to restore the older JSearch modes. The single-request option applies to a provider only when both expanded search and recent priority are off. Search results are still filtered locally. Reset filters if your provider returned related roles with different wording. Verify current details on the original posting. Adzuna descriptions can be excerpts.
4. Scheduled private API calls require both automatic refresh and the separate private API schedule checkbox. Both new providers start disabled. Limits apply per provider and local database. Defaults are 5 daily and 180 per 31 calendar days. JobForge reserves JSearch credits for all pages requested, even if a response is short or fails. Adzuna counts one unit per request. A single five-page JSearch batch can use the full default daily allowance. Manual and scheduled searches share these limits. Refreshes continue from the saved JSearch cursor or Adzuna page. Earlier pages still import if a later page fails. Set zero to pause. Provider limits, billable units, reset dates and charges may differ. Set provider-side spending limits where available. Deleting the workspace resets local counters. Credentials can be removed individually.
5. Hosted browser storage remains separate. Use the installed app for key-based sources. Never paste credentials into a posting, a search field or the public Sources list.
6. In Job Source Settings, use **Test JSearch** or **Test Adzuna** after saving credentials. Each test uses one request with saved defaults and imports nothing. A connected response gives readable postings before IT and duplicate checks. Activity shows source names, counts and errors. A direct OpenWeb Ninja key is required for JSearch.

## Local inference and scheduling

Both editions include the MIT-licensed Model2Vec potion-base-2M model. It ranks your verified text against qualifications, skills and posting details on the device. Templates use your evidence, prioritize relevant bullets within a job, and show missing skills separately. Match ratings are weighted estimates from explicit evidence and preferences. Check every suggested claim and exported page.

### Optional local AI writing on Windows

1. **START_JOBFORGE.bat** checks for Ollama at 127.0.0.1 port 11434. When starting its own service it sets `OLLAMA_NO_CLOUD=1` and binds to loopback. To disable cloud features in an independently running Ollama app, add the same variable to your Windows account, then quit and reopen Ollama. JobForge accepts local models only. If installation failed, install [Ollama for Windows](https://ollama.com/download/windows) and restart JobForge.
2. Check **System → AI Model Settings**. The first successful setup selects Qwen 2.5 7B with a 4,096-token context for an RTX 4060 Ti with 8 GB of VRAM. If you already selected a model the launcher keeps it. Choose 3B for lower memory use. To recover a removed model use **Detect models** and the corresponding download button. After setup, selecting built-in writing and saving keeps automatic setup off. To skip the launcher step entirely set the Windows environment variable `JOBFORGE_OLLAMA` to `0` before launching. This leaves any saved model selection intact.
3. Verify your master resume, open a saved job and generate a fresh draft. Ollama writes the cover letter body and, in Balanced or Aggressive mode, the resume summary. Conservative mode preserves the original summary. Check the method shown on the draft and review every claim against the supporting excerpts. The automated checks can miss errors. If the model is unavailable or a draft fails validation twice, JobForge labels the template fallback.

On Windows, JobForge checks the selected model before sending evidence. If the service has stopped, it tries to start the installed local service silently and waits for it to respond. This step cannot install software or download a model. Setting `JOBFORGE_OLLAMA=0` disables automatic startup. The header and Settings show the current interface version.

### Cover letter voice

Generate a new letter in Cover Letter Studio to use the updated writing style. Existing drafts stay unchanged. Check the method line above the draft. **Ollama** means a local model wrote the body. **Local template** means JobForge selected resume examples and combined them with prepared wording. The browser uses the local template. On Windows it also works when no model is selected, the model is unavailable or its draft does not pass the checks.

When no template example fits, Ollama can review up to 16 ranked work or project excerpts and select up to two by ID. Direct evidence takes priority over transferable experience. Only selected examples reach the writing step. If checks fail, look for the fallback badge and reason. With a local model selected, **Retry with Ollama** on a template letter starts a broader review. A failed retry leaves the draft intact. A successful retry replaces working edits with a new draft that requires approval. Earlier saved versions remain in Document History.

New letters keep the contact header, greeting and signature around three body paragraphs. The opening names the role and employer, identifies the recorded source when known and explains interest using the posting. For JSearch listings, a recognized original publisher takes precedence. A missing source triggers a review reminder outside the document. The second paragraph connects one or two verified examples to the work. JobForge prioritizes required duties and selects a second example only for a different duty. The third paragraph closes with a contribution and thanks. It uses the supplied posting for employer context and does not run an external company search. Review employer names, statements of interest and proposed next steps before approving. Use **Conversational** for a relaxed voice or **Formal federal** to keep the announcement reference.

### Review experience bullet suggestions

Choose **Resume Studio** and generate a fresh private or federal resume with Ollama selected. Balanced considers up to four of the highest-ranked bullets. Aggressive considers up to twelve in small batches and asks for stronger openings. Conservative keeps original experience wording and order. For best results, use one bullet per line starting with a dash, • or * followed by a space under Experience. Duplicate lines, sensitive lines, and unusually short or long bullets can be skipped.

In **Review experience bullets**, compare the highlighted words. **Keep original** is selected initially. Choose **Use suggestion** to change only that line in the working draft. You can switch back or edit the text directly. Manually edited or ambiguous lines must be reviewed in the editor. Use **Show in draft** to locate the changed line. **Approve** saves the current wording directly and shows the included suggestions. **Save draft** keeps the changes without approval. Regenerating replaces the current working draft. Your verified master stays unchanged.

Review tools, quantities, scope and responsibility yourself. Automated checks cannot verify every claim. A model can return no usable changes, and bullet suggestions can still be available when the summary uses a template.

Once installed, local drafting works offline with saved jobs. JobForge sends selected resume excerpts and posting details to Ollama on 127.0.0.1 port 11434. No OpenAI API key or inference fees are required. Refreshing online job sources still uses the internet and any applicable provider quotas. The hosted browser edition uses the built-in model and templates.

Every mode supports user-initiated package generation. Manual and Assisted keep drafting on demand. Semi-autonomous can automatically prepare eligible matches independently of the board refresh interval. Advanced assisted also enables user-initiated Firefox suggestions. The scheduler checks for due work every 30 seconds, including on startup. All modes compute deterministic estimates. Inspect activity logs and refresh the workspace to see background changes.

## Firefox

1. Start the updated desktop app and open [local JobForge](http://localhost:3000) on the same PC. In Firefox open `about:debugging#/runtime/this-firefox`. Click **Reload** next to JobForge Assistant after an update. If missing, choose **Load Temporary Add-on** and select **extension/manifest.json** from the updated folder. Repeat the load after restarting Firefox. Pin JobForge Assistant to the toolbar.
2. Open the toolbar popup. A saved key is checked on opening. **Test saved connection** repeats the check without importing a job. If you need a key, use the desktop **Settings gear → Browser Extension → Generate pairing key** (or **Replace pairing key**) and **Copy pairing key**. Paste it under **Local pairing key** and click **Pair**. Wait for **Paired**. Firefox checks a new key before saving it. Replacing or revoking a key in the desktop app immediately invalidates the old one. Keep the key and Firefox profile private. If JobForge cannot be reached, check that both versions match and that the desktop app opens at the link above. A page access warning on a restricted tab does not prevent pairing.
3. On an authorized job page choose **Import to JobForge** for immediate import. Optionally select the description first to limit the imported description. Choose **Review or paste posting** for editable fields or when extraction fails. Check the title, employer, location and qualifications. Select **Open in JobForge to tailor** to go straight to that job. If it already exists, the saved copy opens. Review extracted qualifications in the app. When a site restricts page access, use manual entry.
4. In **Master Resume → Firefox autofill records**, review the employment and education entries extracted on upload. The parser recognizes `Title | Employer` followed by `Location • May 2022 – Present` and duties, or dates and location on the heading. It accepts `School | Degree | Major` and `Degree in Field | School` followed by graduation and concentration lines. Missing dates stay blank. Use YYYY-MM for month fields. Older profiles can show suggestions for empty or unchanged imported sections. Check them and select **Save verified version** before using Firefox. Manual edits to these records are separate from the resume text. After editing the text, choose **Rebuild from resume text** to replace recognized sections in the editor after confirmation.
5. Imports work in all modes. For autofill, choose **Settings → Workflow → Autonomy → Advanced assisted** and save. This mode also allows automatic draft preparation for eligible matches. On an employer application, open the extension and select **Open application sidebar**. Select **Connect to local JobForge**, search by employer, title or job ID, select the corresponding saved job and click **Review fields on this page**. Check the displayed site and job carefully. The optional **Page access and privacy → Allow this site** grants the extension access to the current HTTPS host across page loads. Without that grant, reopen the toolbar popup after navigating. You can revoke access in the sidebar. Switching tabs or sites clears the selection. Refresh jobs and documents after changing approvals.
6. Verify the mapping for each existing employment or education entry. Add repeated sections on the employer page if necessary. Check desired fields. The sidebar lists detected empty required fields and counts distinct reviewed steps using locally stored hashes of page headings and labels per job. This is a review history, not a completion percentage. Recheck after dynamic changes and scan each new page. Supported custom dropdowns require a linked listbox and one exact matching option. Hidden fields, embedded frames and other custom controls may require manual entry.
7. On narrative questions, choose a style, draft unanswered questions, review supporting facts and edit any wording. Check each response to include it. **Save reviewed answers for reuse** stores only selected responses against this job. **Fill selected fields** shares the selected values with the current employer form. Employers may save values immediately. Save wanted answers before switching pages or rescanning. Review the actual form after filling.
8. Use **Prepare approved attachments** to download a selected approved PDF or DOCX. Manually attach the file, complete sensitive questions, advance and submit yourself. No automatic navigation, upload or submission. The Firefox assistant requires the Windows app. The hosted page does not provide local inference or pairing.


## Privacy, backup and troubleshooting

The local server binds to loopback. It assumes a trusted OS account, local applications and browser extensions. Keep the account and browser profile private. Do not expose this service through a reverse proxy or shared network. The local database and backups contain unencrypted personal information. Public job APIs receive board and search parameters. The desktop launcher disables demo mode.

- **Settings → Export backup** creates a portable JSON and original-file ZIP without pairing or USAJOBS secrets. For a restorable database backup, stop the service and copy the entire **data** directory. Restore that copy only while stopped, then rerun setup for migrations. Revoke pairing before making a restorable backup. **Delete workspace data** clears app records and Windows API entries. Remove external backup copies and clear the extension storage separately.
- Set **JOBFORGE_DATA** to a private directory before setup and startup to relocate storage. **JOBFORGE_OPEN=0** suppresses automatic browser launch.
- If setup fails after Python installation, reopen PowerShell, verify `py -3 --version`, and rerun setup. If port 3000 is occupied, stop the other JobForge instance. Refresh after a server restart to establish a new session.
- A scanned document needs local OCR before import. Split long unbroken URLs or edit down a draft that overflows its page limit. Review the job source slug, network or API key when a feed fails. Do not retry through access restrictions.

## Development

Install requirements-dev.txt in a virtual environment. In **web**, run `npm ci` then `npm run build`. In the project root run `python -m playwright install chromium firefox`, `python -m pytest -q`, and `ruff check server tests migrations`. Set JF_FIREFOX=1 to run the UI test with Playwright Firefox. Tests use a temporary database and synthetic pages. Launch with `python -m server.launch`. Before packaging, rebuild the web app, stage the complete bundle with `git add -A web/dist` and run `python scripts/package.py`. Keep the compiled files on main and in the release tag. Architecture, scope, and remaining work are documented in ARCHITECTURE.md, REQUIREMENTS.md and ROADMAP.md.


For the separate browser build, run the following commands from the project root after installing dependencies. The browser workspace starts empty. The product test intercepts static asset requests and uses synthetic data.

    cd web
    npx vite build --mode site --outDir ../work/browser-build
    cd ..
    python -m scripts.site_workspace work/browser-build
    python -m pytest -q tests/test_browser_workspace.py

Copy the verified Windows ZIP to the root of that output before deployment. Model and location resources are checked in under web/public with their licenses. To regenerate them, run `python scripts/resources.py PATH` with a directory containing the original potion-base-2M tokenizer.json and model.safetensors.

### US-only discovery and source counts

**US only** starts checked on Overview, Private Jobs, Federal Jobs and Recommended Jobs. The switch is shared across these views and remembered in this browser. It uses country and location text, including explicit US remote listings, states, DC and US territories. It hides unconfirmed locations such as “Remote” alone. Uncheck it to see all imported locations immediately. It does not change source queries, scheduling or the Application Tracker.

Refresh feeds reports IT jobs found, new jobs and previously imported jobs for each successful feed before display filters. On Windows, Activity Logs also records counts for scheduled searches. A working feed may have zero new jobs. Check Job Source Settings for missing or paused boards.

### Employer board coverage

The six public boards need no API keys. Each source searches one employer. SmartRecruiters follows the board’s result count in batches of 100 and requests descriptions and qualifications separately for new IT roles. The first refresh can take longer. JobForge limits the time spent on these requests per board. If it reports missing details, refresh later to pick up the remaining postings. The browser edition uses the six built-in boards. Windows can also use custom sources.

### Federal search and travel

On Windows, choose **Federal Jobs → Occupational series → 2210 — Information Technology Management** and **Search USAJOBS**. Clear the keyword for the full series. Select **All five IT series** to query 2210, 1550, 0335, 0854 and 0391 separately. **Any saved series** displays all locally saved federal jobs and searches your configured USAJOBS sources or 2210 by default. The browser edition filters local records and links to the public search site.

The desktop service requests each page of 100 results and reports incomplete searches. Refresh to retry. JobForge keeps previously imported jobs and application records. A refresh can recover schedule, appointment, grade, travel and country information on matching announcements. Structured work schedules and appointment types replace earlier text guesses. Manual corrections stay in place. If the full posting omits travel, the app can request six additional filtered summary searches per series, with pagination as needed, and match announcements by ID.

After upgrading to 1.26.1, search USAJOBS again with a blank keyword for each relevant series. This retrieves structured fields that older imports discarded. Then run **Settings → Job Management → Re-evaluate missing fields** for saved listings. Local review alone cannot recover missing codes from closed announcements.

JobForge estimates experience from the lowest posted GS, GG or IC grade or the lower end of an NH band when stronger evidence is unavailable. These estimates are search aids. Check the announcement for actual qualifications. The GS filter still selects GS grades only. Unsupported bands and grade 00 may remain unclassified.

Travel checkboxes match distinct USAJOBS categories. For example, select both **Not required** and **Occasional travel** to see either. Missing travel defaults to **Not required** and is marked as a default. Clear all boxes to include jobs that mention travel without specifying a category. The counts reflect local postings after other filters, including US only. They can differ from the live site because of location filtering, duplicate announcements and saved jobs that have since closed.

### Activity history

**Activity Logs** shows the latest entries first, 25 per page. Use First, Previous, Next or Last above or below the list. Refresh returns to page one with the latest entries. Desktop history stays in place while you page through it, even if another search finishes. Check **Show old individual imports** to include older per-job messages. Feed imports now log summary counts per source and for the search, plus any errors.


### State-first discovery and search progress in 1.2.0

Choose a home state at launch, skip, or use **Use my location** and confirm the suggested state. JobForge checks the nearest ZIP locally. Your browser or operating system may use location services. JobForge keeps the confirmed state and your prompt choice. Click the state button to edit or remove it. Newest sorting puts that state first unless you enter another location or select **United States now**. Public boards and USAJOBS retain their existing query coverage.

In **Private Jobs** on Windows, leave Location empty to search your home state first. Each enabled search API moves to US results on the next refresh after it signals the end of local results. A typed location takes priority. Without a home state the saved default location still applies. Choose **United States now** to go directly to nationwide results. The area control shows the next step for each service.

Manual and scheduled refreshes share the same position for matching provider, keyword and area. Changing Adzuna page size uses a separate position. Tests use credits but leave progress untouched. Positions are kept in the local database and excluded from exported backups. The first search after upgrading may revisit listings because earlier releases did not save progress. A service can reorder jobs, overlap state and US results or expire a cursor. JobForge skips duplicates and pauses on detected repeated pages or rejected cursors. Once results end, use **Restart search** to check for new jobs at the beginning of the selected area. This uses normal API credits.

**Over 1 week old** appears after seven full calendar days from the posted date. Missing dates stay untagged. **Review extracted fields** suggests IT specialty, experience level, appointment, relocation, telework and travel from the listing. Unclear matches use N/A where available. Check the original listing before relying on defaults. You can correct suggestions without changing the source posting.


### Adzuna diagnostics

Version 1.23.0 requests date sorting without the rejected `sort_dir` parameter. The diagnostic fallback remains available.

With Expanded Adzuna enabled, use **Private Jobs → Refresh feeds**. On the first HTTP 400 or 422 per refresh, JobForge tries the keyword alone, then adds page size, location if selected, the past-day filter and each sort field in turn where applicable. Find **Adzuna diagnostic** in Activity Logs. Each step shows the newly added parameter and outcome. Provider details are limited to recognized words from structured error fields. An error during a step is evidence to investigate, not proof of its cause.

The sequence uses up to seven additional requests within the current allocation, including up to two smaller page sizes. A failed keyword-only probe stops the provider. If sorting fails, JobForge uses the last successful filtered response and keeps that order for the saved daily continuation. Rejected location or past-day filters skip affected searches and leave any independently enabled nationwide or all-dates searches available. Probe results outside the selected scope never advance that search. Normal expanded searching can still spend the remaining day's budget.

### Expanded search recovery in 1.22.0

Expanded JSearch and Expanded Adzuna automatically retry temporary server errors and timeouts up to twice per batch, within the current allocation. Retries wait at least one second and then two seconds. JSearch can step down from 20 pages to 5 to 1. From 1.22.1, Adzuna tries smaller pages when the page-size diagnostic fails. A saved Adzuna position keeps its effective page size. If sizes change, JobForge aligns the next request to the same row offset. Live listings may shift while a search runs.

An isolated failed query yields to the next queued search. Two consecutive exhausted server or query failures pause that provider for this refresh. Credential, access and rate-limit errors stop that provider immediately. Standard searches and connection tests keep their existing request limits.

Activity Logs separates reservations for successful and failed calls and shows the latest recovery. Both count toward JobForge’s limits because failed calls may be billable. Check your provider dashboard for actual charges.

### Getting more JSearch results in 1.21.0

In **Job Source Settings**, enable JSearch and choose **Pro** only if your provider subscription covers the displayed budget. Under **Expanded JSearch**, set **JSearch pages per request** to **20 pages · up to 200 jobs** and save. Use **Private Jobs → Refresh feeds** to collect listings. Leave the keyword blank for multiple topics. **Test JSearch** checks just one page and imports nothing.

[OpenWeb Ninja’s search documentation](https://www.openwebninja.com/api/jsearch/docs) describes up to 10 jobs per page and 1–20 pages per HTTP request. Each page consumes a credit. Pro raises the allowance. The provider controls how many jobs it returns. A refresh can spend the entire remaining daily allowance. Repeated listings, missing links, IT filtering and prior imports reduce the number of new jobs.

Activity Logs reports the total returned before filtering, largest response, HTTP requests, reserved credits and new jobs. If a multi-page response contains 10 results, or fewer positive results with another cursor, Expanded JSearch switches to one page per call for the remaining budget that run. The first reservation stays counted. No cursor means that search has ended. Other active topics and scopes can still use the remaining allowance. If your largest response consistently stays at 10, set the control to **1 page** to avoid a large first reservation. This can take longer due to more network calls.

### JSearch daily discovery in 1.3.0

Under **Job Source Settings → JSearch**, choose **Prioritize today’s JSearch postings** to check the provider’s **today** filter before continuing an independent all-dates search. The provider defines the time window. This is not a guaranteed rolling 24-hour search. A completed daily search resets on the next local calendar day. Refreshes on the same day resume an unfinished batch or continue history. **Restart search** starts both searches over for the selected area and can spend additional credits.

JobForge uses the lowest of the per-refresh page limit, daily credits remaining and 31-day credits remaining. Today’s results come in batches of up to five pages. A 20-page budget might use five pages for today and 15 for history in two calls, or all 20 for today in four calls. JobForge reserves the full requested page count even on short responses and failures. It stops on a provider error and saves successful batches. Activity Logs show requests and reserved credits for each search. The provider can return overlapping or fewer results.

**Credits to reserve for history** defaults to zero. At the default five-page daily cap, one recent batch may take the full allowance every day. Set the reserve to 1 for up to four recent pages and one historical page. A reserve equal to your available budget leaves no room for recent searches while history is available.

Use [OpenWeb Ninja's JSearch plans](https://www.openwebninja.com/api/jsearch#pricing) or [Adzuna's developer portal](https://developer.adzuna.com/login) to check or upgrade provider limits. Raising local limits does not buy credits. A 20-page daily run can reserve 620 credits in 31 days. Check your provider's billing cycle and possible overage fees before enabling automatic refresh.

### Expanded JSearch in 1.4.0

To enable this Windows feature, open **Job Source Settings → JSearch**, check **Include JSearch in private searches**, then choose **Pro** for 300 daily and 10,000 per 31 days. Review your provider plan and usage before clicking **Save settings**. You can also check **Expanded JSearch** to keep your own limits. The preset leaves credentials, scheduled search permissions and provider subscriptions unchanged. Turning off Expanded JSearch restores the previous per-refresh behavior and keeps the daily and 31-day limits you saved.

With 300 credits available and a home state, a single refresh targets 50 credits for local listings posted today, 100 for US listings posted today and 150 for older and current listings in the all-dates search. Each request covers up to 20 pages. Unused allocations transfer to searches that still have results. Without a home state, the app uses your default location or the whole US. Explicit locations limit all queries to the chosen area. **United States now** skips the local stage. The smaller per-refresh page control and history reserve apply only when Expanded JSearch is off.

Leave **Search jobs** blank to use the default keywords and up to 12 additional IT topics. Each line is a separate search. The starting topic rotates daily. Coverage depends on the budget and results. A typed keyword overrides the list. Cursors are independent for each term, area and date filter. Later runs continue active searches. Today's search resets each local day. **Restart search** revisits the beginning and still respects usage caps. An expired or cycling cursor pauses that search. Earlier batches are preserved if later calls fail. See the recovery rules above.

**Overview** and **Private Jobs** show local credit reservations. JobForge estimates a sustainable daily budget from the daily limit, the rolling 31-day limit and when earlier reservations will expire. It deducts credits already reserved today. The projection uses the current daily budget for 31 days. At 300 per day that is 9,300 credits. One manual or scheduled refresh can spend the entire available budget. Disable scheduled API searches if you prefer manual control.

A 300-credit run can request up to 3,000 results before filtering and deduplication. The provider can return fewer listings, including duplicates across topics. JobForge counts requested pages even on failed or short responses. The displayed balance only reflects use in this local database. Check your provider dashboard for billing cycle dates, other account usage and overage fees.


### JSearch credit buttons in 1.5.0

Go to **Job Source Settings → JSearch → JSearch credit limits**. Select a button, review the numbers and choose **Save settings**.

| Button | Daily limit | Rolling 31-day limit | Behavior |
| --- | ---: | ---: | --- |
| Free | 6 | 200 | A full 31 days uses up to 186 credits at this pace. |
| Pro | 300 | 10,000 | Turns on Expanded JSearch for larger batches. |
| Custom | Your choice | Your choice | Restores the last custom pair when you switch back. Enter whole numbers. Zero in either field pauses JSearch. |

These controls preserve existing usage and leave your subscription, provider credentials and scheduled search permissions unchanged. Free and Custom keep your Expanded JSearch setting. Check your [JSearch plan](https://www.openwebninja.com/api/jsearch#pricing) before raising limits. JobForge tracks its own rolling 31 days, which may differ from your provider's billing period. An existing installation keeps its saved limits until you change them.

### Adzuna request buttons and expanded search in 1.7.0

On Windows, open **Job Source Settings → Adzuna** and choose a budget. Check **Include Adzuna in private searches** and select **Save settings**. Selecting a button changes only JobForge's local limits. It does not purchase a plan, activate scheduling or erase usage. Check [your account](https://developer.adzuna.com/login) for actual limits and usage.

| Button | Daily target | Total | What to expect |
|---|---:|---:|---|
| Free | 5 | 25 trial calls | For pending activation. Counts all recorded Adzuna calls in this workspace, including tests. No automatic reset. Starts in standard search mode. |
| API Access · £8 | 160 | 5,000 per 31 days | Enables Expanded Adzuna. Paces below 500 per day, limits requests to 50 per minute and 2,000 per 7 days. Up to 4,960 calls over 31 days at the daily target. |
| Pro · £30 | Editable | Editable | Enables Expanded Adzuna. Enter the minute, daily, weekly and monthly limits shown in your account. Starts paused until all four values are positive. |
| Custom | Editable | Editable | Preserves existing daily and 31-day settings on upgrade. Starts with 50 per minute and 2,000 per week. Retains values separately from Pro. |

**Overview** and **Private Jobs** show the remaining budget for each enabled provider. JobForge counts one Adzuna request per page, including errors and connection tests. Manual and scheduled searches share the same local usage records. Other apps, other workspaces and provider reset dates can make these estimates differ from your account. Set any editable limit to zero to pause.

In **Private Jobs**, select **Refresh feeds**. Expanded Adzuna rotates the default keyword and up to 12 additional IT specialties. A typed keyword runs by itself. With a home state and no typed location, the first searches are local and then national. Choose **United States now** to skip the local search. A typed location restricts the search to that area.

Expanded mode targets half of the available requests for postings from the past day, sorted newest first, and half for all dates. It reallocates unused requests to active searches. A refresh can spend the entire remaining daily budget. Allow several minutes for 160 requests. The recent search starts over each local day, while the all-dates search continues at its saved page. Results can shift between numbered pages. Duplicate checks and repeated-page detection reduce repeat imports. Use **Restart search** to revisit completed or paused searches.

For shorter runs, turn off **Expanded Adzuna**, select **Prioritize Adzuna postings from the past day** and set a page limit from 1 to 20. You can reserve part of this budget for history. With both modes off, the standard single-request option applies. The default page requests 50 listings. The service may return fewer and descriptions may be excerpts.
