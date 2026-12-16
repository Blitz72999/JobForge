# JobForge architecture

Audit on 2026-12-14 found no checkout or matching connected repository. This is a new single-user project.

The React web app is built with Vite and served by FastAPI on the same origin. FastAPI owns SQLite, validation, document conversion and background work. The Firefox popup and sidebar call a restricted API with a paired token. The browser controls navigation, upload and submission. Only job queries go to public feeds. The optional inference worker uses the loopback Ollama service and has no tools. An extractive baseline works offline.

Data flows from immutable imports through manually verified profile versions to ranked jobs, evidence selections, draft revisions and final review. No employer submission endpoint exists. Treat every imported string as untrusted.

## Component boundaries

- server/db.py and migrations own the record store. SQLAlchemy stores validated application aggregates, append-only profile and original binary records, document revisions and activity events. Alembic upgrades on startup.
- server/profile.py extracts candidate fields. The UI requires explicit verification to create the version that feeds matching and drafting.
- server/feeds.py fetches from fixed public HTTPS endpoints. server/jobs.py normalizes imported jobs, applies search preferences, detects duplicates, and computes a weighted estimate over available criteria. Unknown criteria are excluded. The federal matrix uses employment and federal details only.
- SETUP_JOBFORGE.ps1 runs server/local_setup.py interactively once. Subsequent Windows launches check Ollama without prompting, installing software or downloading models. It reuses a running Ollama service or starts a local-only process. A successful local model check marks setup complete in the local database. Later starts respect a disabled or changed selection. Only a preset name is needed for the download.
- server/profile.py derives employment and education records locally. Old profile suggestions are compared against the previous parser output before display. Only verification saves a new profile version.
- server/ai.py serializes Ollama tasks on one worker. Ranking accepts bounded integer indices. server/writer.py requests structured paragraphs with evidence references from local Ollama, checks cited excerpts, numbers and recognized skills, and retries invalid output once. Review is still required. The Windows installer route only pulls the two named local presets. server/tailoring.py sends ranked experience lines in numbered batches to the same worker and screens suggestions against each original line. Resume Studio applies only user-selected changes to unique lines in draft text. server/materials.py orders evidence and composes templates. server/export.py uses a shared page layout for local PDF, DOCX and text.
- server/workflow.py coordinates state changes and scheduled searches. A single server process owns the scheduler. server/main.py serves the API and compiled UI. The same-origin API checks host, session cookie, origin and custom header. A separate extension surface requires a paired bearer key and restricts profile access by autonomy mode.
- web/src contains the React application, local fonts and inline SVG charts. extension contains the Firefox popup, a persistent sidebar and page adapters. Optional per-host access supports page detection across navigation. Only reviewed fields go to the active form. The paired API limits downloads to approved documents. server/screening.py queues direct and STAR drafts locally, checks evidence and limits, and keeps batch approvals separate from generation. No remote scripts, telemetry or external AI APIs are required.

## Trust assumptions

The browser session protects against cross-origin sites. Other processes with local machine access are trusted. This is a personal desktop app, without multi-user isolation or an OS-independent login. Deleting a workspace does not securely erase copies elsewhere. Treat URLs as untrusted and check employer identity before opening a page or filling a field.

## Browser edition and shared data

The Vite site build resolves requests inside the browser. The browserStore module persists structured data and originals in the site's IndexedDB. The site loads an empty workspace and removes previously seeded records marked as samples. No resume, job or prompt goes to an AI endpoint. The PDF.js worker and document libraries are bundled locally. Windows uses its own API, database and export engine.

Both editions use the same skills catalog, ZIP index and quantized Model2Vec resources. WordPiece embeddings and lexical overlap rank evidence. A separate weighted match estimate reports skill overlap and missing evidence. SearchPortal and discovery implement optional per-sector filters, distance and shortlist previews. Both storage engines check candidate state when saving a shortlist. The paired Firefox popup can open a deduplicated job directly via its local numeric ID.

## Resume layout

The Master style uses server/resume_style.json and the bundled Carlito fonts under the SIL Open Font License. The desktop export in server/master.py and offline export in web/src/masterLayout.ts lay out reviewed draft text with the same metrics, section rules and page limits. The React preview draws the local layout as SVG. The user's original PDF is never needed for template rendering. No resume data is stored in the template.


## Windows launcher

Setup creates per-user shortcuts for pythonw.exe. The sign-in shortcut passes --background to server.launch, whereas the Start menu shortcut opens the browser. A workspace file lock prevents duplicate launchers. The tray menu belongs to the local process and opens the loopback URL. The Windows launcher supplies a stop event to FastAPI. Only that instance exposes working desktop controls, behind the same local session and origin checks. A stop request signals the scheduler, Uvicorn drains HTTP work and the lifespan handler waits for scheduled work before removing the tray icon. The app does not terminate Firefox or Ollama.
