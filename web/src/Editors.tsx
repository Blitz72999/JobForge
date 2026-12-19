// Forms for profile, job, document and settings changes. Most mutations pass a request to App's
// run helper, which refreshes the shared state after success.
import { issueOf } from "./descriptionQuality";
import { ResumeReview } from "./ResumeReview";
import { DraftReview } from "./DraftReview";
import { Sources, Pay } from "./Openings";
import { version } from "../package.json";
import { SkillReview, reviewSource } from "./SkillReview";
import { skillSuggestions } from "./skillSuggestions";
import { Availability, ExpirationControls } from "./ExpirationControls";
import { FederalApplication } from "./FederalApplication";
import { AdzunaStatus } from "./AdzunaStatus";
import { JobManagement } from "./JobManagement";
import { JobSelect } from "./JobTools";
import { scoreWarning } from "./PrivateMatches";
import { PostingAge } from "./PostingAge";
import boards from "../../server/boards.json";
import federalSeries from "../../server/series.json";
import { MasterPreview } from "./MasterPreview";
import {
  useRef,
  useLayoutEffect,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { hosted } from "./api";
import { items } from "./localMatch";
import { specialties } from "./discovery";
import { diffWordsWithSpace } from "diff";
import {
  X,
  Upload,
  Download,
  Plus,
  ExternalLink,
  Check,
  Trash2,
  Save,
  FileText,
  Sparkles,
  RotateCw,
  ArrowRight,
  Bookmark,
} from "lucide-react";
import {
  type Job,
  type State,
  type Run,
  type Data,
  labelDate,
  request,
} from "./api";
type Context = {
  state: State;
  run: Run;
  go: (page: string, id?: number) => void;
  open: (id: number) => void;
};
type Form = { v: Data; set: (x: Data) => void };
// Build a controlled group of inputs from field descriptors so the parent can save the
// resulting draft together.
function Fields({ v, set, fields }: { fields: string } & Form) {
  return (
    <div className="fields">
      {fields.split("|").map((f) => {
        const [key, label, type = "text", options] = f.split(":");
        const p = {
          value: v[key] ?? "",
          onChange: (e: any) =>
            set({
              ...v,
              [key]:
                type === "number" ? Number(e.target.value) : e.target.value,
            }),
        };
        return (
          <label
            className={type === "area" || type === "full" ? "wide" : ""}
            key={key}
          >
            {label}
            {type === "area" ? (
              <textarea
                rows={key === "description" || key === "experience" ? 6 : 3}
                {...p}
              />
            ) : type === "select" ? (
              <select {...p}>
                {p.value && !options.split(",").includes(p.value) && (
                  <option value={p.value}>{p.value}</option>
                )}
                {options.split(",").map((o) => (
                  <option key={o} value={o}>
                    {o || "Choose…"}
                  </option>
                ))}
              </select>
            ) : (
              <input type={type === "full" ? "text" : type} {...p} />
            )}
          </label>
        );
      })}
    </div>
  );
}
function Select({
  label,
  value,
  set,
  values,
}: {
  label: string;
  value: string;
  set: (v: string) => void;
  values: string[];
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        {values.map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
    </label>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.currentTarget === e.target) close();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="card modal"
      >
        <div className="between">
          <h2>{title}</h2>
          <button className="icon" onClick={close} aria-label="Close">
            <X />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
const jobFields =
  "sector:Sector:select:,Private,Federal|title:Job title *|company:Company *|location:Location|salary:Salary range|mode:Workplace:select:,Remote,Hybrid,On-site|employment:Employment type|url:Application URL:full|description:Job description:area";
const extras =
  "category:IT specialty:select:,N/A,Information Technology," +
  Object.keys(specialties).join(",") +
  "|country:Country or country code|level:Experience level:select:,Entry level / new grad,Junior,Mid-level,Senior,Expert,N/A|schedule:Schedule:select:,Full-time,Part-time,Intermittent,Shift work,Job sharing,Multiple schedules,N/A|appointment:Appointment:select:,Permanent,Multiple appointment types,Temporary,Term,Seasonal,Contract,Internship,N/A|travel:Travel (e.g. 25%)|relocation:Relocation:select:,Authorized,Not authorized,N/A|telework:Telework:select:,Eligible,Not eligible,N/A|skills:Technical skills|requisition:Requisition ID|posted:Posted:date|deadline:Deadline:date|experience:Experience:area|education:Education:area|required:Required qualifications:area|preferred:Preferred qualifications:area|clearance:Clearance|citizenship:Citizenship|series:Federal series|grade:Grade|specialized:Specialized experience:area|substitution:Education substitution|eligibility:Hiring authorities and eligibility|assessment:Assessment|documents:Required documents";
export function AddJob({ run, open, sector }: Context & { sector: string }) {
  const [v, set] = useState<Data>({ sector });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        run(async () => {
          const id = await request("jobs", v);
          open(id);
        }, "Job added");
      }}
    >
      <p>
        Paste the full posting, including required and preferred qualifications.
        Confirm the extracted fields after saving.
      </p>
      <Fields v={v} set={set} fields={jobFields} />
      <details>
        <summary>Qualifications and federal fields</summary>
        <Fields v={v} set={set} fields={extras} />
      </details>
      <button disabled={!v.company || !v.title} className="btn primary">
        <Plus />
        Add job
      </button>
    </form>
  );
}
function clean(obj: Data = {}) {
  const { id, stamp, verified, ...rest } = obj;
  return rest;
}
// An upload starts an editable draft. Accepted suggestions change this draft until the user
// verifies and saves a new profile version.
export function Profile({ state, run, job, open }: Context & { job?: Job }) {
  const [v, set] = useState<Data>(
    hosted && state.demo
      ? {}
      : { ...clean(state.profiles[0]), ...state.autofillUpdates },
  );
  // Unclassified lines are visible for review but never sent to matching,
  // drafting or verification as part of the professional summary.
  const [otherText, setOtherText] = useState("");
  const verification = useRef<HTMLInputElement>(null);
  const savedSkills = new Set(
    items(hosted && state.demo ? "" : state.profiles[0]?.skills).map((s) =>
      s.toLowerCase(),
    ),
  );
  const addedSkills = items(v.skills).filter(
    (s) => !savedSkills.has(s.toLowerCase()),
  );
  const suggestions = skillSuggestions(v);
  const [ok, O] = useState(false);
  const [showRecords, show] = useState(
    !!Object.keys(state.autofillUpdates || {}).length,
  );
  const [notice, notify] = useState(
    showRecords
      ? "Updated autofill suggestions from your saved resume. Check the entries below and save a verified version to use them in Firefox."
      : "",
  );
  const rebuild = () =>
    run(
      async () => {
        const next = await request("profile/records", {
          experience: v.experience || "",
          education: v.education || "",
        });
        const found = ["roles", "schools"].filter((k) => next[k].length);
        if (!found.length) {
          notify(
            "No records recognized. Add entries below or check the resume text.",
          );
          return;
        }
        if (
          found.some((k) => v[k]?.length) &&
          !confirm(
            "Replace the recognized sections in this editor with newly extracted records? Unsaved changes to those records will be lost.",
          )
        )
          return;
        set({ ...v, ...Object.fromEntries(found.map((k) => [k, next[k]])) });
        notify(
          "Rebuilt " +
            found
              .map((k) => (k === "roles" ? "employment" : "education"))
              .join(" and ") +
            ". Check each entry before saving.",
        );
        O(false);
      },
      "",
      false,
    );

  return (
    <div>
      <div className="two">
        <section className="card pane">
          <div className="between">
            <h2>Professional profile</h2>
            <label className="btn primary">
              <Upload />
              Upload master resume
              <input
                hidden
                type="file"
                accept=".docx,.pdf,.txt"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (!f) return;
                  const fd = new FormData();
                  fd.append("file", f);
                  run(async () => {
                    const { unassigned, ...imported } = await request(
                      "import",
                      fd,
                    );
                    setOtherText(unassigned || "");
                    set(imported);
                    show(true);
                    notify(
                      "Review the records extracted from your upload. Add any missing details before saving.",
                    );
                    O(false);
                  }, "Review parsed details before verifying.");
                  e.target.value = "";
                }}
              />
            </label>
          </div>
          <p>
            PDF, DOCX or TXT · 5 MB maximum.{" "}
            {hosted
              ? "The file is read and stored only in this browser. Use Settings to clear it."
              : "Files stay on this computer."}{" "}
            Review every skill and remove any you cannot substantiate before
            saving.
          </p>
          <ResumeReview
            key={v.original}
            draft={v}
            unassigned={otherText}
            run={run}
            apply={(patch, unassigned) => {
              setOtherText(unassigned);
              set({ ...v, ...patch });
              O(false);
              notify(
                "Review the changes and save a verified version. Rebuild autofill entries if needed.",
              );
            }}
          />
          {hosted && state.demo && (
            <p>
              Saving your first verified version replaces the sample profile.
              Remove sample jobs in Settings.
            </p>
          )}
          {job && (
            <button className="link" onClick={() => open(job.id)}>
              Return to {job.title} at {job.company}
            </button>
          )}
          <Fields
            v={v}
            set={(x) => {
              set(x);
              O(false);
            }}
            fields="name:Full name *|email:Email|phone:Phone|location:Address or location|links:Professional links:full|summary:Professional summary:area|experience:Employment history and accomplishments:area|skills:Technical skills (comma separated):area|education:Education:area|projects:Projects:area|certifications:Certifications:area|salary:Salary expectations|availability:Availability|authorization:Work authorization|clearance:Clearance|eligibility:Federal eligibility and preferences:area|federal:Federal employment details (employer, dates, hours per week, series, grade and supervisor):area"
          />
          {!hosted && (
            <details className="inset">
              <summary>Achievement library</summary>
              <p>
                Keep one verified action and result per line. Include the
                employer and actual impact. JobForge can use relevant examples
                in summaries and letters after you save a verified version.
              </p>
              <label>
                Additional accomplishments
                <textarea
                  rows={5}
                  value={v.achievements || ""}
                  onChange={(e) => {
                    set({ ...v, achievements: e.target.value });
                    O(false);
                  }}
                />
              </label>
            </details>
          )}
          {!hosted && (
            <details
              open={showRecords}
              onToggle={(e) => show(e.currentTarget.open)}
            >
              <summary>
                Firefox autofill records · {v.roles?.length || 0} jobs ·{" "}
                {v.schools?.length || 0} schools
              </summary>
              {notice && <p className="mint">{notice}</p>}
              <p>
                Uploads fill these entries automatically. If you edit Employment
                history or Education above, rebuild the entries or edit them
                below. Missing dates stay blank. Use YYYY-MM for month fields.
              </p>
              <button className="btn" onClick={rebuild}>
                <RotateCw />
                Rebuild from resume text
              </button>
              {["roles", "schools"].map((k) => {
                const roles = k === "roles",
                  rows: Data[] = v[k] || [];
                const change = (next: Data[]) => {
                  set({ ...v, [k]: next });
                  O(false);
                };
                return (
                  <section key={k} className="stack">
                    <h3>{roles ? "Employment" : "Education"}</h3>
                    {rows.map((record, i) => (
                      <div key={i} className="inset">
                        <Fields
                          v={record}
                          set={(entry) =>
                            change(rows.map((r, n) => (n === i ? entry : r)))
                          }
                          fields={
                            roles
                              ? "title:Job title|employer:Employer|location:Work location|start:Start date|end:End date|description:Responsibilities:area"
                              : "school:School|degree:Degree|major:Field of study|concentration:Concentration|location:School location|start:Start date|end:End or graduation date"
                          }
                        />
                        <button
                          className="link"
                          onClick={() => change(rows.filter((_, n) => n !== i))}
                        >
                          Remove entry
                        </button>
                      </div>
                    ))}
                    <button
                      className="btn"
                      disabled={rows.length >= (roles ? 50 : 30)}
                      onClick={() => change([...rows, {}])}
                    >
                      <Plus />
                      {roles ? "Add employment" : "Add school"}
                    </button>
                  </section>
                );
              })}
            </details>
          )}
          <label className="check">
            <input
              type="checkbox"
              ref={verification}
              checked={ok}
              onChange={(e) => O(e.target.checked)}
            />
            I have verified the facts and dates above.
          </label>
          <button
            className="btn primary"
            disabled={!ok || !v.name}
            onClick={() =>
              run(async () => {
                await request("profile", { ...v, verified: true });
                O(false);
                notify("");
                if (job) open(job.id);
              }, "New profile version saved")
            }
          >
            <Save />
            Save verified version
          </button>
        </section>
        <div className="stack">
          {!hosted && (
            <SkillReview
              key={JSON.stringify([state.settings.model, reviewSource(v)])}
              profile={v}
              model={state.settings.model}
              add={(name) => {
                set({
                  ...v,
                  skills: [v.skills, name].filter(Boolean).join(", "),
                });
                O(false);
              }}
            />
          )}
          <section className="card pane">
            {suggestions.length > 0 && (
              <div className="skillReview">
                <h2>Suggested skills</h2>
                <p>
                  Review the resume evidence below. Add only skills you used,
                  then save a verified version to update your matches.
                </p>
                {suggestions.map(({ skill, evidence }) => (
                  <div className="inset" key={skill}>
                    <h3 className="proposedSkill">{skill}</h3>
                    <strong className="reviewLabel">
                      Why this skill was suggested
                    </strong>
                    <p>{evidence}</p>
                    <button
                      className="btn"
                      onClick={() => {
                        set({
                          ...v,
                          skills: [v.skills, skill].filter(Boolean).join(", "),
                        });
                        O(false);
                      }}
                    >
                      Add {skill}
                    </button>
                  </div>
                ))}
              </div>
            )}
            <h2>Skills for matching · {items(v.skills).length}</h2>
            <p>
              Click a skill to remove it. Add others in the technical skills
              field.
            </p>
            <div className="tags">
              {items(v.skills).map((skill) => (
                <button
                  className="skill"
                  key={skill}
                  onClick={() => {
                    set({
                      ...v,
                      skills: items(v.skills)
                        .filter((x) => x !== skill)
                        .join(", "),
                    });
                    O(false);
                  }}
                >
                  {skill} <X size={12} />
                </button>
              ))}
            </div>
          </section>
          <section className="card pane">
            <h2>Federal work history</h2>
            <p>
              For each position, include employer, job title, month/year dates,
              hours per week and relevant accomplishments. Include series and
              grade for past federal work only.
            </p>
          </section>
          <section className="card pane">
            <h2>Version history</h2>
            <p>Select a version to review or restore it as a new copy.</p>
            {(hosted && state.demo ? [] : state.profiles).map((p, i) => (
              <button
                key={p.id}
                className="result"
                onClick={() => {
                  setOtherText("");
                  set(clean(p));
                  O(false);
                }}
              >
                Version {state.profiles.length - i} · {labelDate(p.stamp)}
                <RotateCw size={16} />
              </button>
            ))}
          </section>
          <section className="card pane">
            <h2>Original files</h2>
            <p>
              Imported files remain unchanged. Check parsed text against the
              original, including contact details and employment dates.
            </p>
            {state.files.map((f) => (
              <button
                className="result"
                key={f.id}
                onClick={() =>
                  run(
                    () => request("original/" + f.id, undefined, "GET", true),
                    "",
                    false,
                  )
                }
              >
                {f.name}
                <Download size={16} />
              </button>
            ))}
          </section>
        </div>
      </div>
      {addedSkills.length > 0 && (
        <div className="skillSaveNotice">
          <div role="status">
            <strong>
              {addedSkills.length === 1
                ? "1 unsaved skill"
                : addedSkills.length + " unsaved skills"}
            </strong>
            <p>
              Verify your resume and select <b>Save verified version</b> to use{" "}
              {addedSkills.length === 1 ? "this skill" : "these skills"} in
              matches.
            </p>
          </div>
          <button
            className="btn primary"
            onClick={() => {
              verification.current?.focus({ preventScroll: true });
              verification.current?.scrollIntoView({ block: "center" });
            }}
          >
            <Save size={16} />
            Go to verification
          </button>
        </div>
      )}
    </div>
  );
}
// Group the generated materials and outstanding checks for a single application before the user
// exports anything.
function PackageReview({
  job,
  profile,
  docs,
  go,
}: {
  job: Job;
  profile: Data;
  docs: Data[];
  go: Context["go"];
}) {
  const warnings = new Set<string>();
  const normalize = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();
  if (docs.some((d) => d.profileId !== profile.id))
    warnings.add(
      "A draft uses an older master resume. Regenerate to use the latest verified version.",
    );
  if (docs[0].profileId !== docs[1].profileId)
    warnings.add("The documents use different resume versions.");
  for (const d of docs) {
    const fields: [string, string][] = [
      ["name", profile.name],
      ["email", profile.email],
      ["phone", profile.phone],
    ];
    if (d.kind !== "Resume" || d.template !== "Master") {
      fields.push(["job title", job.title]);
      if (!job.federal || d.kind === "Cover letter")
        fields.push(["employer", job.company]);
    }
    if (job.federal)
      fields.push(
        ["announcement", job.requisition],
        ["grade", job.grade],
        ["series", job.series],
      );
    const text = normalize(d.text);
    const missing = fields
      .filter(([, value]) => value && !text.includes(normalize(value)))
      .map(([label]) => label);
    if (missing.length)
      warnings.add(
        d.kind +
          " · Verify " +
          missing.join(", ") +
          ". Expected wording was missing.",
      );
    for (const note of d.checks || []) warnings.add(note);
  }
  return (
    <section className="inset package-review" aria-label="Application package">
      <div className="between">
        <h2>Application package</h2>
        <small>{docs.filter((d) => d.approved).length} of 2 approved</small>
      </div>
      {warnings.size ? (
        [...warnings].map((w) => (
          <p key={w} className="warn">
            {w}
          </p>
        ))
      ) : (
        <p className="mint">
          Profile and listed job details match both drafts.
        </p>
      )}
      <p>
        Checks compare saved profile versions and look for contact and job
        details. Review all claims and dates yourself.
      </p>
      {docs.map((d) => (
        <details key={d.kind}>
          <summary>
            {d.kind} · {d.approved ? "Approved" : "Draft"}
          </summary>
          <WritingStatus draft={d} />
          <small>{d.mode}</small>
          <div className="package-text">{d.text}</div>
        </details>
      ))}
      {docs[0].suggestions?.length > 0 && (
        <p>
          {docs[0].suggestions.length} experience suggestions in Resume Studio.
          Only your saved choices appear here.
        </p>
      )}
      <div className="toolbar">
        <button className="btn" onClick={() => go("Resume Studio", job.id)}>
          Review resume
        </button>
        <button
          className="btn"
          onClick={() => go("Cover Letter Studio", job.id)}
        >
          Review cover letter
        </button>
        {!hosted && (
          <button className="btn" onClick={() => go("Answer Library", job.id)}>
            Screening questions
          </button>
        )}
      </div>
    </section>
  );
}

// Show gaps from the qualification report alongside the selected job so users can check the
// underlying wording.
function MissingEvidence({ items }: { items: string[] }) {
  const groups = new Map<string, string[]>();
  for (const item of items) {
    const i = item.indexOf(" · ");
    const label = i < 0 ? "Other" : item.slice(0, i);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push(i < 0 ? item : item.slice(i + 3));
  }
  return (
    <details className="missingEvidence">
      <summary>Missing evidence ({items.length})</summary>
      {[...groups].map(([label, rows]) => (
        <div key={label}>
          <h3>{label}</h3>
          <ul>
            {rows.map((text, i) => (
              <li key={i}>{text}</li>
            ))}
          </ul>
        </div>
      ))}
    </details>
  );
}

// Let users supply the full posting when the feed only provided an excerpt. Re-evaluation then
// has more text to work from.
function AdzunaDescription({
  job,
  run,
  dirty,
}: {
  job: Job;
  run: Run;
  dirty: boolean;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <section className="inset adzunaDetails">
      <div className="toolbar">
        <h3>
          {job.enrichment?.source
            ? "Matched with " + job.enrichment.source
            : job.fullDescription
              ? "Full description added"
              : "Adzuna search result"}
        </h3>
        <AdzunaStatus job={job} />
      </div>
      <p>
        {job.enrichment?.url
          ? "Fields and match ratings use the employer’s posting. Existing drafts stay unchanged."
          : job.enrichment?.source
            ? "Fields and match ratings use the longer listing found locally. Check the original before applying. Existing drafts stay unchanged."
            : job.fullDescription
              ? "Fields and match ratings use your pasted posting. Existing drafts stay unchanged."
              : job.enrichment?.reason ||
                "Adzuna limits search descriptions to 500 characters. Qualifications may be missing from this match."}
      </p>
      {job.enrichment?.url && (
        <a href={job.enrichment.url} target="_blank" rel="noreferrer">
          View employer posting ↗
        </a>
      )}
      {!job.fullDescription && job.employerCheck?.reason && (
        <p className="hint">
          {job.employerCheck.reason}{" "}
          {job.employerCheck.source && job.employerCheck.source + " · "}
          {!job.employerCheck.after
            ? job.employerCheck.state === "review"
              ? "Check possible matches in Job Management."
              : "Waiting for another source."
            : job.employerCheck.attempts >= 3
              ? "Automatic attempts exhausted."
              : "Next check after " +
                new Date(job.employerCheck.after * 1000).toLocaleString() +
                "."}
        </p>
      )}
      {job.enrichment?.excerpt && (
        <details>
          <summary>Original Adzuna excerpt</summary>
          <p>{job.enrichment.excerpt}</p>
        </details>
      )}
      {job.url && (
        <a className="link" href={job.url} target="_blank" rel="noreferrer">
          Open listing via Adzuna <ExternalLink size={14} />
        </a>
      )}
      <details>
        <summary>
          {job.fullDescription
            ? "Update full description"
            : "Add full description"}
        </summary>
        <label>
          Full job description
          <textarea
            rows={7}
            maxLength={50000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Paste the employer’s full posting, including qualifications."
          />
        </label>
        <p className="hint">
          {dirty
            ? "Save your edits under Review extracted fields first."
            : "Replaces the stored description and refreshes inferred fields locally. Saved corrections, notes and drafts are kept."}
        </p>
        <button
          className="btn primary"
          disabled={
            busy || dirty || !text.trim() || text.trim() === job.description
          }
          onClick={async () => {
            setBusy(true);
            const result = await run(
              () =>
                request("jobs/" + job.id + "/description", {
                  description: text,
                }),
              "Description and extracted fields updated",
            );
            if (result) setText("");
            setBusy(false);
          }}
        >
          Save and re-extract fields
        </button>
      </details>
    </section>
  );
}

// Seed the editor from the saved job and inferred fields. Keep the original separate for
// comparison when saving.
function jobFieldsForEdit(j: Job) {
  return Object.fromEntries(
    (jobFields + "|" + extras)
      .split("|")
      .map((f) => f.split(":")[0])
      .map((k) => [k, j[k]]),
  );
}

// Bring the listing, match explanation and actions together for the job selected in App.
export function JobDetails({
  job: j,
  state,
  go,
  run,
  open,
}: Context & { job: Job }) {
  const [v, set] = useState<Data>({
    status: j.status,
    notes: j.notes,
    followup: j.followup,
    applied: j.applied,
    answers: j.answers.map((a) => a.id),
  });
  const [matrix, M] = useState<Data[]>([]);
  useEffect(() => {
    if (j.federal)
      run(async () => M(await request("jobs/" + j.id + "/matrix")), "", false);
  }, [j.id, j.required, j.specialized, state.profiles[0]?.id]);
  useEffect(() => set((old) => ({ ...old, status: j.status })), [j.status]);
  const [corrected, edit] = useState<Data>(() => jobFieldsForEdit(j));
  useEffect(() => edit(jobFieldsForEdit(j)), [j.id, j.description]);
  const needsProfile =
    !state.profiles.length || (hosted && state.demo && !j.sample);
  const r = needsProfile ? null : j.report;
  const issue = issueOf(j);
  const dirty = Object.keys(corrected).some((k) => corrected[k] !== j[k]);
  const resumeKind = j.federal ? "Federal resume" : "Resume";
  const pair = [j.drafts[resumeKind], j.drafts["Cover letter"]].filter(Boolean);
  const [mode, setMode] = useState<string>(
    j.drafts[resumeKind]?.mode || "Balanced",
  );
  const drafts = Object.values(j.drafts).filter(
    (d) => pair.length !== 2 || !pair.includes(d),
  );
  const path = "jobs/" + j.id;
  return (
    <>
      <div className="between">
        <div>
          <h1>{j.title}</h1>
          <small>
            {j.sample ? "Sample · " : ""}
            {j.federal
              ? "Federal · " + [j.series, j.grade].filter(Boolean).join(" · ")
              : "Private sector"}
          </small>
          <p>{[j.company, j.location, j.mode].filter(Boolean).join(" · ")}</p>
          {j.salary && (
            <p>
              <Pay job={j} detail />
            </p>
          )}
          <Sources job={j} open={open} />
        </div>
        <button
          className="icon"
          aria-label="Bookmark"
          onClick={() =>
            run(() => request(path, { saved: !j.saved }), "Bookmark updated")
          }
        >
          <Bookmark
            className={j.saved ? "mint" : ""}
            fill={j.saved ? "currentColor" : "none"}
          />
        </button>
      </div>
      <Availability job={j} details />
      <FederalApplication job={j} />
      {needsProfile ? (
        <button
          className="btn primary"
          onClick={() => go("Master Resume", j.id)}
        >
          <Upload />
          Upload master resume to tailor
        </button>
      ) : (
        <>
          <div className="toolbar">
            <button
              className="btn primary"
              onClick={() => {
                if (
                  pair.length &&
                  !confirm(
                    "Replace this job’s resume and cover letter, including edits and approvals, with new drafts from your latest verified profile?",
                  )
                )
                  return;
                run(
                  () =>
                    request(path + "/prepare?replace=true&mode=" + mode, {}),
                  "Application package ready for review",
                );
              }}
            >
              <Sparkles />
              Generate Application Package
            </button>
            <Select
              label="Optimization"
              value={mode}
              set={setMode}
              values={["Conservative", "Balanced", "Aggressive"]}
            />
          </div>
          {pair.length === 2 && (
            <PackageReview
              job={j}
              profile={state.profiles[0]}
              docs={pair}
              go={go}
            />
          )}
        </>
      )}
      {pair.length !== 2 && (
        <div className="toolbar">
          <button className="btn" onClick={() => go("Resume Studio", j.id)}>
            <FileText /> Tailor resume
          </button>
          <button
            className="btn"
            onClick={() => go("Cover Letter Studio", j.id)}
          >
            Cover letter
          </button>
          {!hosted && (
            <button className="btn" onClick={() => go("Answer Library", j.id)}>
              Answers
            </button>
          )}
        </div>
      )}
      {issue && (
        <div className="inset">
          <strong className="warn">Check description</strong>
          <p>
            {issue}{" "}
            {r?.provisionalScore != null && (
              <>
                Provisional overlap of {r.provisionalScore}% covers only the
                available text.{" "}
              </>
            )}
            Excluded from recommendations and automatic drafts.
          </p>
          {!hosted && j.canCheckPublic && (
            <button
              className="btn"
              disabled={dirty}
              title={
                dirty
                  ? "Save your edits first"
                  : "Check the public page without using search credits"
              }
              onClick={() =>
                run(
                  () => request(path + "/public-description", {}),
                  "Updated description and refreshed match. Review earlier drafts.",
                )
              }
            >
              Check public posting
            </button>
          )}
          {!hosted && !j.federal && j.source !== "Adzuna" && (
            <p>
              Open the saved posting in Firefox with automatic updates enabled
              for its site, or correct the description manually. Leave the
              desktop app running.
            </p>
          )}
        </div>
      )}
      {j.recoveredAt && (
        <details className="inset">
          <summary>
            Updated from {j.descriptionSource} ·{" "}
            {new Date(j.recoveredAt).toLocaleString()}
          </summary>
          <p>Review any earlier drafts. Original description</p>
          <p>{j.firstDescription || "No text was supplied."}</p>
        </details>
      )}
      {!hosted && j.source === "Adzuna" && (
        <AdzunaDescription
          key={j.description}
          job={j}
          run={run}
          dirty={dirty}
        />
      )}
      {r ? (
        <div className="inset">
          <div className="between">
            <h2 className="mint">
              {r.score == null ? "Unscored" : r.score + "% match"} ·{" "}
              {r.recommendation}
              <PostingAge posted={j.posted} />
            </h2>
            <button
              className="link"
              onClick={() =>
                run(() => request(path + "/analyze", {}), "Evidence ranked")
              }
            >
              <Sparkles size={16} />
              Analyze
            </button>
          </div>
          {scoreWarning(j) && (
            <p className="warn">
              <strong>{scoreWarning(j)}</strong> · Scored on{" "}
              {Object.keys(r.scores || {}).join(", ") || "available criteria"}.
              Check the full posting before relying on the available criteria.
            </p>
          )}
          {!!r.criticalGaps?.length && (
            <p className="warn">
              <strong>
                Missing core evidence · {r.criticalGaps.join(", ")}
              </strong>
              <br />
              The title or a mandatory requirement names this specialty. The
              match is capped at 25% and excluded from recommendations. Review
              your experience before adding any skill.
            </p>
          )}
          <p>{r.explanation}</p>
          {r.confidence && (
            <p>
              <b>{r.confidence} posting detail</b> · Confidence reflects the
              available requirements. Actual hiring decisions depend on the
              employer.
            </p>
          )}
          {!!r.evidenceLinks?.length && (
            <details className="inset">
              <summary>
                Skills supported by your experience · {r.evidenceLinks.length}
              </summary>
              <p>
                These inferences count toward this estimate. Check the excerpts
                before adding a skill to your master resume.
              </p>
              {r.evidenceLinks.map((a: Data) => (
                <p key={a.skill}>
                  <strong className="mint">{a.skill}</strong> · {a.section}
                  <br />
                  {a.text}
                </p>
              ))}
              <button
                className="link"
                onClick={() => go("Master Resume", j.id)}
              >
                Review master resume
              </button>
            </details>
          )}
          {r.durations?.map((d: Data, i: number) => (
            <p key={i}>
              {d.skill} · Roles mentioning this skill span {d.months} distinct
              months against {d.required} requested. Overlapping months count
              once. Check actual time using the skill.
            </p>
          ))}
          <div className="tags">
            {Object.entries(r.scores).map(([k, v]) => (
              <span key={k}>
                {k} {String(v)}%
              </span>
            ))}
          </div>
          <div className="tags">
            {r.transferable.map((x: string) => (
              <span className="hit" key={x}>
                <Check size={13} />
                {x}
              </span>
            ))}
          </div>
          {!!r.skillGaps?.length && (
            <p className="warn">
              Missing skill evidence · {r.skillGaps.join(", ")}
            </p>
          )}
          {r.flags.length > 0 && (
            <section className="verification">
              <h3>Review checks</h3>
              <p className="hint">
                “Confirm eligibility” and other review checks do not subtract
                points from your match score. Verify eligibility, citizenship
                and clearance directly with the employer. Scored requirements
                are listed separately.
              </p>
              {r.flags.map((x: string) => (
                <p key={x} className="warn">
                  {x}
                </p>
              ))}
            </section>
          )}
          {!!r.missing.length && <MissingEvidence items={r.missing} />}
          {j.analysis && (
            <>
              <h3>{j.analysis.method}</h3>
              <p>{j.analysis.evidence.join("\n")}</p>
            </>
          )}
        </div>
      ) : (
        <button className="link" onClick={() => go("Master Resume", j.id)}>
          Verify your profile to calculate a match <ArrowRight size={15} />
        </button>
      )}
      {j.federal && (
        <section>
          <h2>Federal qualification matrix</h2>
          <p>
            {j.series} {j.grade} · Review the current announcement and agency
            page limit. Verify dates, hours per week, grade and eligibility.
          </p>
          {j.level && j.level !== "N/A" && (
            <p>
              <b>Experience level · {j.level}</b>
              {j.gradeBasis &&
                " — estimated from the lowest posted grade, " +
                  j.gradeBasis +
                  ". Check the agency’s actual requirements below."}
            </p>
          )}
          {!matrix.length && (
            <p>
              No specialized requirements were identified. Review the original
              announcement.
            </p>
          )}
          {matrix.map((m, i) => (
            <div className="inset" key={i}>
              <b>{m.requirement}</b>
              <p>
                {m.strength} · {m.missing}
              </p>
              <p>Suggested evidence · {m.recommendation}</p>
            </div>
          ))}
        </section>
      )}
      <details>
        <summary>Posting · {j.source}</summary>
        {j.source === "Adzuna" && (
          <a
            href="https://www.adzuna.com/"
            className="adzuna"
            target="_blank"
            rel="noreferrer"
          >
            Adzuna
          </a>
        )}
        {j.source === "USAJOBS" ? (
          <div className="federalText">
            {(j.description || "See the original announcement.")
              .split("\n\n")
              .map((block: string, i: number) => {
                const [label, ...body] = block.split("\n");
                return body.length ? (
                  <div key={i}>
                    <h4>{label}</h4>
                    <p>{body.join("\n")}</p>
                  </div>
                ) : (
                  <p key={i}>{block}</p>
                );
              })}
          </div>
        ) : (
          <p>{j.description || "No description provided."}</p>
        )}
        {("employment:Employment|" + extras).split("|").map((x) => {
          const [k, label] = x.split(":");
          if (
            j.source === "USAJOBS" &&
            (k === "documents" ||
              (["assessment", "education", "specialized"].includes(k) &&
                j.description?.includes(j[k])))
          )
            return null;
          return j[k] ? (
            <p key={k}>
              <b>{label}</b> · {j[k]}
              {k === "travel" && j.assumedTravel
                ? " (default, not listed)"
                : ""}
            </p>
          ) : null;
        })}
      </details>
      <details>
        <summary>Review extracted fields</summary>
        {Object.keys(j.originals || {}).length > 0 && (
          <p className="hint">
            Check suggested values against the posting. N/A means no clear
            match.
            {j.assumedTravel &&
              " Travel defaults to Not required because the posting did not specify it."}
          </p>
        )}
        <Fields v={corrected} set={edit} fields={jobFields + "|" + extras} />
        <button
          className="btn"
          onClick={() =>
            run(
              () =>
                request(path + "/correct", {
                  ...corrected,
                  ...Object.fromEntries(
                    Object.entries(j.originals || {}).filter(
                      ([k]) => corrected[k] === j[k],
                    ),
                  ),
                  howToApply: j.howToApply,
                  source: j.source,
                }),
              "Requirements updated",
            )
          }
        >
          Save job details
        </button>
        {j.original && (
          <details>
            <summary>Original posting</summary>
            <p>{j.original.description}</p>
          </details>
        )}
      </details>
      <h2>Application review</h2>
      {!needsProfile && pair.length === 1 && (
        <button
          className="btn"
          onClick={() =>
            run(
              () => request(path + "/prepare?mode=" + mode, {}),
              "Materials prepared for review",
            )
          }
        >
          <Sparkles />
          Prepare missing documents
        </button>
      )}
      {drafts.map((d) => (
        <details key={d.kind}>
          <summary>
            {d.kind} · {d.approved ? "Approved" : "Draft"}
          </summary>
          <p>{d.text}</p>
        </details>
      ))}
      {!Object.keys(j.drafts).length && <p>No documents prepared yet.</p>}
      {state.answers
        .filter((a) => !a.job || a.job === j.id)
        .map((a) => (
          <label key={a.id} className="check">
            <input
              type="checkbox"
              checked={v.answers.includes(a.id)}
              onChange={(e) =>
                set({
                  ...v,
                  answers: e.target.checked
                    ? [...v.answers, a.id]
                    : v.answers.filter((n: number) => n !== a.id),
                })
              }
            />
            {a.question} — {a.answer}
          </label>
        ))}
      <p>
        Check all documents and answers. Follow the original submission
        instructions, then record your status here.
      </p>
      {j.url && (
        <a className="btn" href={j.url} target="_blank" rel="noreferrer">
          Open original listing <ExternalLink />
        </a>
      )}
      <div className="fields">
        <Select
          value={v.status}
          label="Status"
          values={state.statuses}
          set={(status) => set({ ...v, status })}
        />
      </div>
      <Fields
        v={v}
        set={set}
        fields="applied:Applied on:date|followup:Follow up:date|notes:Interview notes:area"
      />
      <button
        className="btn primary"
        onClick={() => run(() => request(path, v), "Application updated")}
      >
        <Check />
        Save changes
      </button>
      <details>
        <summary>History</summary>
        {j.history.map((h, i) => (
          <p key={i}>
            {labelDate(h.stamp)} · {h.status}
          </p>
        ))}
        {j.submitted && (
          <>
            <h3>Recorded at submission</h3>
            {Object.values<Data>(j.submitted.drafts).map((d) => (
              <details key={d.kind}>
                <summary>{d.kind}</summary>
                <p>{d.text}</p>
              </details>
            ))}
            {j.submitted.answers.map((a: Data) => (
              <p key={a.id}>
                {a.question} · {a.answer}
              </p>
            ))}
          </>
        )}
      </details>
    </>
  );
}
function comparison(original: string, text: string, side: boolean) {
  return diffWordsWithSpace(original, text).map((p, i) =>
    (side ? p.added : p.removed) ? null : (
      <span key={i} className={p.added ? "added" : p.removed ? "removed" : ""}>
        {p.value}
      </span>
    ),
  );
}
// Use the saved generation result, never the currently selected model.
// A resume may have Ollama bullet suggestions even if its summary fell back.
function WritingStatus({ draft: d }: { draft: Data }) {
  const letter = d.kind === "Cover letter";
  const fallback =
    d.writingIssue ||
    (!d.generated &&
      /unavailable|failed checks|no matching work/i.test(d.method || ""));
  const badge = d.generated
    ? letter
      ? "Ollama wrote the letter"
      : "Ollama wrote the summary"
    : d.suggestions?.length
      ? "Template summary · Ollama bullet suggestions"
      : !letter && d.mode === "Conservative"
        ? "Conservative · Original wording"
        : fallback
          ? "Template fallback"
          : "Local template";
  return (
    <div className="writingStatus">
      <span
        className={
          "writerBadge " +
          (d.generated ? "success" : fallback ? "fallback" : "")
        }
      >
        {badge}
      </span>
      <span>{d.method}</span>
      {d.elapsedSeconds != null && (
        <small>
          Generated in {d.elapsedSeconds}s
          {d.writingModel && !d.generated
            ? " · Attempted " + d.writingModel
            : ""}
        </small>
      )}
      {d.reviewStatus && (
        <small>
          {d.reviewStatus}
          {d.edited ? " · Applies to original generation only" : ""}
        </small>
      )}
      {d.broaderReview && d.generated && (
        <small>
          Ollama reviewed broader experience. Check how the examples relate to
          this role.
        </small>
      )}
      {fallback && (
        <p className="warn" role="status">
          {d.writingIssue || "This older draft has no detailed failure reason."}
        </p>
      )}
    </div>
  );
}

// Keep proposed rewrites available for individual review before they become part of the draft.
function BulletReview({
  suggestions,
  text,
  update,
  saved,
  approved,
  locate,
}: {
  suggestions: Array<{ original: string; suggestion: string }>;
  text: string;
  update: (value: string) => void;
  saved: string;
  approved: boolean;
  locate: (line: string) => void;
}) {
  const lines = text.split("\n");
  return (
    <details open={!approved} className="bullet-review">
      <summary>
        {approved ? "Review approved wording" : "Review experience bullets"} ·{" "}
        {suggestions.length}
      </summary>
      <p>
        Choose the wording for each bullet. Check scope, tools and results
        before saving. Your master resume stays unchanged.
      </p>
      {suggestions.map(({ original, suggestion }, i) => {
        const matches = lines.flatMap((line, n) =>
          line === original || line === suggestion ? [n] : [],
        );
        const index = matches[0];
        const locked = matches.length !== 1;
        const selected = lines[index];
        const pending = !saved.split("\n").includes(selected);
        return (
          <fieldset key={original}>
            <legend>Bullet {i + 1}</legend>
            <div className="compare">
              {[original, suggestion].map((value, k) => (
                <label key={k}>
                  <span>
                    <input
                      type="radio"
                      name={"bullet-" + i}
                      disabled={locked}
                      checked={!locked && lines[index] === value}
                      onChange={() =>
                        update(
                          lines
                            .map((row, n) => (n === index ? value : row))
                            .join("\n"),
                        )
                      }
                    />
                    {k ? "Use suggestion" : "Keep original"}
                  </span>
                  <span>
                    {comparison(original.slice(2), suggestion.slice(2), !k)}
                  </span>
                </label>
              ))}
            </div>
            {!locked && (
              <div className="between">
                <small className={pending ? "warn" : "mint"}>
                  {selected === suggestion ? "Suggestion" : "Original"} ·{" "}
                  {pending
                    ? "In draft · Save or approve to keep this change"
                    : approved
                      ? "Approved"
                      : "Saved"}
                </small>
                <button className="link" onClick={() => locate(selected)}>
                  Show in draft
                </button>
              </div>
            )}
            {locked && (
              <p>
                Edited or repeated bullet. Review this line directly in the
                draft.
              </p>
            )}
          </fieldset>
        );
      })}
    </details>
  );
}

// Generate or reopen materials for the selected posting. Document history lets users revisit a
// particular version.
export function Studio({
  job: j,
  initialKind,
  state,
  change,
  letter,
  run,
  go,
  open,
}: Context & {
  job?: Job;
  initialKind?: string;
  change: (n: number) => void;
  letter: boolean;
}) {
  const [kind, H] = useState(
    initialKind ??
      (letter ? "Cover letter" : j?.federal ? "Federal resume" : "Resume"),
  );
  const d = j?.drafts[kind];
  const [v, set] = useState<Data>({
    tone:
      !hosted &&
      letter &&
      state.settings.letterTone &&
      state.settings.letterTone !== "Automatic"
        ? state.settings.letterTone
        : j?.federal
          ? "Formal federal"
          : "Professional",
    mode: "Balanced",
    template: letter ? "Modern" : "Master",
    pages: 2,
  });
  const editor = useRef<HTMLTextAreaElement>(null);
  const [text, W] = useState(""),
    [compare, C] = useState(false);
  useLayoutEffect(() => {
    W(d?.text ?? "");
    if (d)
      set({ mode: d.mode, tone: d.tone, pages: d.pages, template: d.template });
    C(false);
  }, [j?.id, kind, d?.updated]);
  if (!j)
    return (
      <section className="card pane">
        <h2>Select a job</h2>
        <JobSelect jobs={state.jobs} set={change} />
        {!state.jobs.length && (
          <button className="btn" onClick={() => go("Private Jobs")}>
            Find jobs
          </button>
        )}
      </section>
    );
  const p =
    state.profiles.find((p) => p.id === d?.profileId) ?? state.profiles[0];
  if (!p || (hosted && state.demo && !j.sample))
    return (
      <button className="btn primary" onClick={() => go("Master Resume", j.id)}>
        Verify a master resume first
      </button>
    );
  const original = [
    "name",
    "email",
    "phone",
    "location",
    "links",
    "summary",
    "skills",
    "experience",
    "projects",
    "education",
    "certifications",
    ...(kind === "Federal resume"
      ? ["federal", "eligibility", "clearance"]
      : []),
  ]
    .map((k) => p[k])
    .filter(Boolean)
    .join("\n\n");
  const path = "jobs/" + j.id;
  const changed =
    d && (text !== d.text || Object.keys(v).some((k) => v[k] !== d[k]));
  // Compare the server's saved text to the proposed wording so an
  // approval receipt always reflects what will actually be exported.
  const accepted = (d?.suggestions || []).filter((item: Data) =>
    d?.text.split("\n").includes(item.suggestion),
  );
  const approvedNow = d?.approved && !changed;
  function locate(line: string) {
    C(false);
    requestAnimationFrame(() => {
      const field = editor.current;
      if (!field) return;
      const start = ("\n" + text + "\n").indexOf("\n" + line + "\n");
      if (start < 0) return;
      field.focus({ preventScroll: true });
      field.setSelectionRange(start, start + line.length);
      field.scrollIntoView({ block: "center" });
    });
  }
  function save(approved: boolean) {
    run(
      () => request(path + "/revision", { kind, ...v, text, approved }),
      approved ? "Approved" : "Draft saved",
    );
  }

  return (
    <div className="stack">
      <section className="card pane">
        <div className="between">
          <h2>
            {letter
              ? v.tone === "Formal federal"
                ? "Federal cover letter"
                : "Private industry cover letter"
              : kind === "Federal resume"
                ? "USAJOBS resume"
                : "Private industry resume"}
          </h2>
          <button
            className="link"
            onClick={() =>
              go(letter ? "Resume Studio" : "Cover Letter Studio", j.id)
            }
          >
            {letter ? "Review resume" : "Review cover letter"}
          </button>
        </div>
        <p>
          {hosted ? "On-device AI" : "Local AI"} prioritizes verified evidence
          for this posting.{" "}
          {state.demo &&
            hosted &&
            "This is a sample profile. Upload your master resume to personalize it."}
        </p>
        {(kind === "Federal resume" ||
          (letter && v.tone === "Formal federal")) && (
          <p>
            Verify dates, hours per week and the hiring agency’s instructions.{" "}
            <a
              className="mint"
              target="_blank"
              rel="noreferrer"
              href="https://usajobshelp.opm.gov/hc/en-us/articles/52839989720851-How-do-I-write-a-resume-for-a-federal-job"
            >
              USAJOBS guidance
            </a>
          </p>
        )}
        <JobSelect jobs={state.jobs} value={j.id} set={change} />
        <div className="options">
          {!letter && (
            <Select
              label="Resume template"
              value={kind}
              set={(k) => {
                H(k);
                if (k === "Federal resume")
                  set({ ...v, pages: Math.min(2, v.pages) });
              }}
              values={["Resume", "Federal resume"]}
            />
          )}
          {letter ? (
            <Select
              label="Letter style"
              values={[
                "Professional",
                "Concise",
                "Technical",
                "Formal federal",
                "Conversational",
                ...(!hosted ? ["Confident"] : []),
              ]}
              value={v.tone}
              set={(tone) => set({ ...v, tone })}
            />
          ) : (
            <Select
              label="Optimization"
              values={["Conservative", "Balanced", "Aggressive"]}
              value={v.mode}
              set={(mode) => set({ ...v, mode })}
            />
          )}
          <Select
            label="Formatting"
            values={
              letter ? ["Modern", "Classic"] : ["Master", "Modern", "Classic"]
            }
            value={v.template}
            set={(template) => set({ ...v, template })}
          />
          <Select
            label="Page limit"
            values={
              kind === "Federal resume" ? ["1", "2"] : ["1", "2", "3", "4", "5"]
            }
            value={String(v.pages)}
            set={(pages) => set({ ...v, pages: +pages })}
          />
          <button
            className="btn primary"
            onClick={() => {
              if (!d || confirm("Replace this draft with a new version?"))
                run(
                  () => request(path + "/generate", { ...v, kind }),
                  "Draft generated",
                );
            }}
          >
            <Sparkles />
            {d ? "Regenerate" : "Generate"}
          </button>
        </div>
        {!letter && v.template === "Master" && (
          <p>
            Master uses a centered header, navy section rules and bold titles in
            PDF and Word.{" "}
            {d &&
              d.template !== "Master" &&
              "Save draft to apply the layout to your existing text."}
          </p>
        )}
        {!letter && !hosted && (
          <p>
            {v.mode === "Conservative"
              ? "Keep the original summary and experience bullets."
              : state.settings.model
                ? "Ollama will draft a summary and suggest changes for up to " +
                  (v.mode === "Balanced" ? 4 : 12) +
                  " experience bullets. Review suggestions before saving."
                : "Enable Ollama in AI Model Settings for a tailored summary and experience bullet suggestions."}
          </p>
        )}
      </section>
      <section className="card pane">
        <div className="between">
          <h2>
            {kind} {d && "· " + (d.approved && !changed ? "Approved" : "Draft")}
          </h2>
          <button className="link" onClick={() => open(j.id)}>
            Application review <ArrowRight size={16} />
          </button>
        </div>
        {d ? (
          <>
            <WritingStatus draft={d} />
            {!hosted && (
              <DraftReview
                key={d.updated}
                text={text}
                update={W}
                options={v}
                run={run}
                job={j}
                letter={letter}
                canRewrite={
                  !!(
                    letter &&
                    state.settings.model &&
                    d.profileId === state.profiles[0]?.id
                  )
                }
              />
            )}
            {!hosted &&
              !d.generated &&
              (letter || v.mode !== "Conservative") &&
              (state.settings.model ? (
                <button
                  className="btn"
                  onClick={() => {
                    if (
                      confirm(
                        "Retry with " +
                          state.settings.model +
                          " using your latest verified profile? A successful draft will replace current edits and require new approval. A failed retry keeps this draft.",
                      )
                    ) {
                      run(
                        () =>
                          request(path + "/generate?retryOllama=true", {
                            ...v,
                            kind,
                          }),
                        "Ollama draft ready for review",
                      );
                    }
                  }}
                >
                  <RotateCw />
                  Retry with Ollama
                </button>
              ) : (
                <button
                  className="link"
                  onClick={() => go("AI Model Settings")}
                >
                  Choose a local model in AI Model Settings
                </button>
              ))}
            <p>
              Verified profile from {labelDate(p.stamp)}. Review every change
              before sharing.
            </p>
            {d.profileId !== state.profiles[0].id && (
              <p className="warn">
                A newer verified profile is available. Regenerate to use it.
              </p>
            )}
            {!!d.focus?.length && (
              <p className="mint">Prioritized skills · {d.focus.join(", ")}</p>
            )}
            {d.checks?.map((x: string) => (
              <p key={x} className="warn">
                {x}
              </p>
            ))}
            <details>
              <summary>
                {d.generated
                  ? "Review the evidence used by Ollama"
                  : "Job qualifications and supporting evidence"}
              </summary>
              <p>
                {[j.required, j.specialized, j.skills, j.preferred]
                  .filter(Boolean)
                  .join("\n") || j.description}
              </p>
              <h3>Profile excerpts</h3>
              <p>{d.evidence?.join("\n")}</p>
            </details>
            {d.unsupported.length > 0 && (
              <p className="warn">
                Unsupported keywords excluded · {d.unsupported.join(", ")}
              </p>
            )}
            {!letter && !!d.suggestions?.length && (
              <>
                {approvedNow && (
                  <div className="approvalReceipt" role="status">
                    <strong>
                      Approved and saved · {accepted.length} of{" "}
                      {d.suggestions.length} suggestions included
                    </strong>
                    {accepted.map((item: Data) => (
                      <p key={item.original}>
                        {item.suggestion}{" "}
                        <button
                          className="link"
                          onClick={() => locate(item.suggestion)}
                        >
                          Show in draft
                        </button>
                      </p>
                    ))}
                    <small>
                      Downloads use this saved version. Your master resume is
                      unchanged.
                    </small>
                  </div>
                )}
                <BulletReview
                  key={d.updated}
                  suggestions={d.suggestions}
                  text={text}
                  update={W}
                  saved={d.text}
                  approved={approvedNow}
                  locate={locate}
                />
              </>
            )}
            {!letter && d.generated && d.suggestions?.length === 0 && (
              <p>
                No validated bullet changes available. Original wording
                retained.
              </p>
            )}
            {!letter && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={compare}
                  onChange={(e) => C(e.target.checked)}
                />
                Compare with master resume
              </label>
            )}
            {!letter && v.template === "Master" && (
              <MasterPreview text={text} pages={v.pages} kind={kind} />
            )}
            {compare ? (
              <div className="compare">
                <div>
                  <h3>Original · removals</h3>
                  <article>{comparison(original, text, true)}</article>
                </div>
                <div>
                  <h3>Tailored · additions</h3>
                  <article>{comparison(original, text, false)}</article>
                </div>
              </div>
            ) : (
              <textarea
                ref={editor}
                aria-label="Draft"
                className="editor"
                value={text}
                onChange={(e) => W(e.target.value)}
              />
            )}
            {changed && (
              <p className="warn" role="status">
                Unsaved changes · Save draft or approve to update downloads.
              </p>
            )}
            {approvedNow && (
              <p className="mint" role="status">
                Approved version saved. Downloads include your edits.
              </p>
            )}
            <div className="toolbar">
              {[false, true].map((approved) => (
                <button
                  key={String(approved)}
                  className={"btn " + (approved ? "primary" : "")}
                  disabled={approved && approvedNow}
                  onClick={() => save(approved)}
                >
                  {approved
                    ? approvedNow
                      ? "Approved and saved"
                      : "Approve"
                    : "Save draft"}
                </button>
              ))}
              {["docx", "pdf", "txt"].map((fmt) => (
                <button
                  disabled={changed}
                  className="btn"
                  key={fmt}
                  onClick={() =>
                    run(
                      () =>
                        request(
                          path +
                            "/export?kind=" +
                            encodeURIComponent(kind) +
                            "&fmt=" +
                            fmt,
                          undefined,
                          "GET",
                          true,
                        ),
                      "",
                      false,
                    )
                  }
                >
                  <Download />
                  {fmt.toUpperCase()}
                </button>
              ))}
            </div>
          </>
        ) : (
          <p className="empty">
            Choose your options above and generate a draft for {j.company}.
          </p>
        )}
      </section>
    </div>
  );
}
function blankQuestion(): Data {
  return {
    question: "",
    answer: "",
    style: "Auto",
    words: 0,
    characters: 0,
    selected: false,
  };
}
// Keep application questions editable. Generated answers still require the applicant to review
// the content.
export function Answers({ state, run, job }: Context & { job?: Job }) {
  const [target, T] = useState<number | null>(job?.id ?? null);
  const [rows, R] = useState<Data[]>([blankQuestion()]);
  function patch(i: number, change: Data) {
    R((old) =>
      old.map((r, n) => (n !== i ? r : { ...r, selected: false, ...change })),
    );
  }
  const requestData = ({ question, words, characters, style }: Data) => ({
    job: target,
    question,
    words,
    characters,
    style,
  });
  async function draft(i: number, fresh = false) {
    const data = await request("screen", { ...requestData(rows[i]), fresh });
    patch(i, { ...data, answer: data.answer || rows[i].answer });
  }
  const selected = rows.filter((r) => r.selected);
  return (
    <div className="two">
      <section className="card pane">
        <h2>Screening questions</h2>
        <p>
          Draft answers with your verified profile and the selected job. Auto
          uses STAR for behavioral questions. Verify the situation, task, action
          and result before saving. Handle sensitive questions on the employer
          site.
        </p>
        {!state.settings.model && (
          <p className="warn">
            Enable Ollama in AI Model Settings for original responses. Profile
            excerpts and saved answers are still available.
          </p>
        )}
        <JobSelect
          blank
          jobs={state.jobs}
          value={target ?? 0}
          set={(job) => {
            if (
              rows.some((r) => r.answer) &&
              !confirm("Change job and clear the answers in this editor?")
            )
              return;
            T(job || null);
            R(rows.map((r) => ({ ...blankQuestion(), question: r.question })));
          }}
        />
        {rows.map((v, i) => {
          const count = v.answer.trim().match(/\S+/g)?.length || 0;
          const invalid =
            !v.question.trim() ||
            !v.answer.trim() ||
            (v.characters > 0 && v.answer.length > v.characters) ||
            (v.words > 0 && count > v.words) ||
            v.method?.startsWith("Sensitive question");
          return (
            <section className="inset" key={i}>
              <div className="between">
                <strong>Question {i + 1}</strong>
                {rows.length > 1 && (
                  <button
                    className="link"
                    onClick={() => R(rows.filter((_, n) => n !== i))}
                  >
                    Remove
                  </button>
                )}
              </div>
              <label>
                Question
                <textarea
                  rows={3}
                  value={v.question}
                  maxLength={2000}
                  onChange={(e) =>
                    patch(i, {
                      question: e.target.value,
                      method: "",
                      evidence: [],
                    })
                  }
                />
              </label>
              <Select
                label="Response style"
                value={v.style}
                values={["Auto", "Direct", "STAR"]}
                set={(style) => patch(i, { style })}
              />
              <div className="fields">
                {["words", "characters"].map((k) => (
                  <label key={k}>
                    Maximum {k}
                    <input
                      min="1"
                      max={k === "words" ? 10000 : 50000}
                      placeholder="No limit"
                      type="number"
                      value={v[k] || ""}
                      onChange={(e) => patch(i, { [k]: +e.target.value })}
                    />
                  </label>
                ))}
              </div>
              <button
                className="btn"
                disabled={!v.question.trim()}
                onClick={() => run(() => draft(i, true), "", false)}
              >
                <Sparkles />
                Generate new answer
              </button>
              {v.method && <p>{v.method}</p>}
              {v.evidence?.length > 0 && (
                <details>
                  <summary>Supporting profile excerpts</summary>
                  {v.evidence.map((line: string, n: number) => (
                    <p key={n}>{line}</p>
                  ))}
                </details>
              )}
              <label>
                Answer
                <textarea
                  rows={6}
                  value={v.answer}
                  onChange={(e) => patch(i, { answer: e.target.value })}
                />
              </label>
              <small className={invalid && v.answer ? "warn" : ""}>
                {count} words · {v.answer.length} characters
              </small>
              <label className="check">
                <input
                  type="checkbox"
                  disabled={!!invalid}
                  checked={v.selected}
                  onChange={(e) => patch(i, { selected: e.target.checked })}
                />
                I reviewed this answer
              </label>
            </section>
          );
        })}
        <div className="toolbar">
          <button
            className="btn"
            disabled={rows.length >= 30}
            onClick={() => R([...rows, blankQuestion()])}
          >
            <Plus />
            Add question
          </button>
          <button
            className="btn"
            disabled={!rows.some((r) => r.question.trim() && !r.answer.trim())}
            onClick={() =>
              run(
                async () => {
                  for (let i = 0; i < rows.length; i++)
                    if (rows[i].question.trim() && !rows[i].answer.trim())
                      await draft(i);
                },
                "",
                false,
              )
            }
          >
            Draft unanswered questions
          </button>
          <button
            className="btn primary"
            disabled={!selected.length}
            onClick={() =>
              run(async () => {
                await request("review", {
                  items: selected.map((r) => ({
                    ...requestData(r),
                    answer: r.answer,
                  })),
                });
                const remaining = rows.filter((r) => !r.selected);
                R(remaining.length ? remaining : [blankQuestion()]);
              }, "Reviewed answers saved")
            }
          >
            Approve &amp; save ({selected.length})
          </button>
        </div>
      </section>
      <section className="card pane">
        <h2>Approved answers</h2>
        {!state.answers.length && <p>No approved answers yet.</p>}
        {state.answers.map((a) => (
          <div className="inset" key={a.id}>
            <small>
              {a.job
                ? state.jobs.find((j) => j.id === a.job)?.company || "Saved job"
                : "General answer"}
            </small>
            <p>
              <b>{a.question}</b>
            </p>
            <p>{a.answer}</p>
            <button
              className="link"
              disabled={rows.length >= 30}
              onClick={() => {
                const next = {
                  ...blankQuestion(),
                  question: a.question,
                  answer: a.answer,
                  method: "Reused · check employer and role",
                };
                R(
                  rows.length === 1 && !rows[0].question && !rows[0].answer
                    ? [next]
                    : [...rows, next],
                );
              }}
            >
              Reuse
            </button>
            <button
              className="icon"
              aria-label="Remove answer"
              onClick={() =>
                run(
                  () => request("answers/" + a.id, undefined, "DELETE"),
                  "Removed",
                )
              }
            >
              <Trash2 />
            </button>
          </div>
        ))}
      </section>
    </div>
  );
}
const jsearchPresets = {
  Free: [6, 200],
  Pro: [300, 10000],
} as const;

function validLimit(n: unknown) {
  return typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
}

// Translate a plan button into editable usage limits. The provider actually enforces its own
// subscription.
function JSearchLimits({ v, set }: Form) {
  type Mode = keyof typeof jsearchPresets | "Custom";
  const [mode, select] = useState<Mode>(
    () =>
      (Object.keys(jsearchPresets) as (keyof typeof jsearchPresets)[]).find(
        (key) => {
          const [daily, period] = jsearchPresets[key];
          return daily === v.JSearchDaily && period === v.JSearchPeriod;
        },
      ) ?? "Custom",
  );
  const valid = validLimit(v.JSearchDaily) && validLimit(v.JSearchPeriod);
  function choose(next: Mode) {
    if (next === mode && next !== "Pro") return;
    const custom =
      mode === "Custom" && valid
        ? [v.JSearchDaily, v.JSearchPeriod]
        : v.JSearchCustomLimits;
    const [daily, period] =
      next === "Custom"
        ? (custom ?? [v.JSearchDaily, v.JSearchPeriod])
        : jsearchPresets[next];
    set({
      ...v,
      JSearchDaily: daily,
      JSearchPeriod: period,
      JSearchCustomLimits: custom,
      JSearchExpanded: next === "Pro" || v.JSearchExpanded,
    });
    select(next);
  }
  return (
    <div className="jsearchLimits">
      <h3>JSearch credit limits</h3>
      <div
        className="budgetChoices"
        role="group"
        aria-label="JSearch credit limits"
      >
        {(["Free", "Pro", "Custom"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={mode === name}
            onClick={() => choose(name)}
          >
            <b>
              {name}
              {mode === name && <Check size={16} aria-hidden="true" />}
            </b>
            <span>
              {name === "Custom"
                ? "Enter your limits"
                : jsearchPresets[name][0] +
                  " daily\n" +
                  jsearchPresets[name][1].toLocaleString("en-US") +
                  " per 31 days"}
            </span>
          </button>
        ))}
      </div>
      {mode === "Custom" && (
        <div className="fields">
          {(["JSearchDaily", "JSearchPeriod"] as const).map((key) => (
            <label key={key}>
              {key === "JSearchDaily"
                ? "JSearch daily limit"
                : "JSearch 31-day limit"}
              <input
                type="number"
                min="0"
                step="1"
                max={Number.MAX_SAFE_INTEGER}
                value={v[key]}
                aria-invalid={!validLimit(v[key])}
                onChange={(e) =>
                  set({
                    ...v,
                    [key]: e.target.value === "" ? "" : Number(e.target.value),
                  })
                }
              />
            </label>
          ))}
        </div>
      )}
      {!valid ? (
        <p role="alert">
          Enter a whole number of credits, zero or higher, in each field.
        </p>
      ) : (
        <p className="hint">
          {mode === "Free"
            ? "Free includes 200 credits a month. Six per day uses up to 186 over 31 days."
            : mode === "Pro"
              ? "The Pro button enables Expanded JSearch. At 300 per day, you can use up to 9,300 over 31 days."
              : "Use whole credits. Zero in either field pauses JSearch."}{" "}
          {mode === "Custom" &&
            v.JSearchExpanded &&
            v.JSearchPeriod > 0 &&
            v.JSearchDaily > Math.floor(v.JSearchPeriod / 31) &&
            "Expanded JSearch may lower the daily budget to stay within the rolling limit. "}
          Choose Save settings to apply. Your subscription and existing credit
          usage stay the same.
        </p>
      )}
    </div>
  );
}

const adzunaFields = [
  ["AdzunaDaily", "daily budget"],
  ["AdzunaPeriod", "31-day limit"],
  ["AdzunaWeek", "7-day limit"],
  ["AdzunaMinute", "per-minute limit"],
] as const;
function validAdzuna(v: Data) {
  return adzunaFields.every(([key]) => validLimit(v[key]));
}
// Validate the related Adzuna usage windows together before passing the settings back to the
// form.
function AdzunaLimits({ v, set }: Form) {
  const mode = v.AdzunaPlan;
  const editable = mode === "Custom" || mode === "Pro";
  const options = {
    Free: "5 daily\n25 trial calls total",
    Access: "160 daily\n5,000 per 31 days",
    Pro: "Use your Pro limits",
    Custom: "Set request limits",
  };
  function choose(next: string) {
    if (next === mode) {
      if (next === "Access" || next === "Pro")
        set({ ...v, AdzunaExpanded: true });
      return;
    }
    const updated: Data = { ...v, AdzunaPlan: next };
    if (editable && validAdzuna(v))
      updated["Adzuna" + mode + "Limits"] = adzunaFields.map(([key]) => v[key]);
    const values =
      next === "Free"
        ? [5, 25, 25, 5]
        : next === "Access"
          ? [160, 5000, 2000, 50]
          : (updated["Adzuna" + next + "Limits"] ??
            (next === "Pro" ? [0, 0, 0, 0] : [5, 180, 2000, 50]));
    adzunaFields.forEach(([key], i) => {
      updated[key] = values[i];
    });
    updated.AdzunaExpanded =
      next === "Access" ||
      next === "Pro" ||
      (next === "Custom" && v.AdzunaExpanded);
    if (next === "Free") updated.AdzunaRecentFirst = false;
    set(updated);
  }
  return (
    <div className="jsearchLimits">
      <h3>Adzuna request limits</h3>
      <div
        className="budgetChoices"
        role="group"
        aria-label="Adzuna request limits"
      >
        {Object.entries(options).map(([name, desc]) => (
          <button
            key={name}
            type="button"
            aria-pressed={name === mode}
            onClick={() => choose(name)}
          >
            <b>
              {name === "Access"
                ? "API Access · £8"
                : name === "Pro"
                  ? "Pro · £30"
                  : name}
              {mode === name && <Check size={16} aria-hidden="true" />}
            </b>
            <span>{desc}</span>
          </button>
        ))}
      </div>
      {editable && (
        <div className="fields">
          {adzunaFields.map(([key, label]) => (
            <label key={key}>
              Adzuna {label}
              <input
                type="number"
                min="0"
                max={Number.MAX_SAFE_INTEGER}
                step="1"
                value={v[key]}
                aria-invalid={!validLimit(v[key])}
                onChange={(e) =>
                  set({
                    ...v,
                    [key]: e.target.value === "" ? "" : Number(e.target.value),
                  })
                }
              />
            </label>
          ))}
        </div>
      )}
      {!validAdzuna(v) ? (
        <p role="alert">Enter whole numbers of requests, zero or higher.</p>
      ) : (
        <p className="hint">
          {mode === "Free"
            ? "For pending activation. Counts all Adzuna calls recorded in this workspace, including connection tests. The 25 calls do not reset."
            : mode === "Access"
              ? "Paced at 160 of 500 daily requests, up to 4,960 in 31 days. Limits also apply at 50 per minute and 2,000 per week."
              : (mode === "Pro"
                  ? "Enter all four limits from your Adzuna Pro account. "
                  : "") +
                (adzunaFields.some(([key]) => !v[key])
                  ? "Adzuna is paused while any limit is zero."
                  : "Expanded search paces requests across 31 days.")}{" "}
          Save settings to apply. Changing buttons keeps usage and does not
          change your subscription.
        </p>
      )}
    </div>
  );
}

// Show provider-specific controls while sharing the credential and search configuration flow.
function SearchProvider({
  name,
  v,
  set,
  run,
  refresh,
  info,
}: Form & {
  name: string;
  run: Run;
  refresh: () => Promise<void>;
  info?: Data;
}) {
  const [secret, edit] = useState<Data>({});
  const [result, setResult] = useState("");
  return (
    <section className="card pane">
      <div className="between">
        <h2>{name}</h2>
        <a
          className="link"
          target="_blank"
          rel="noreferrer"
          href={
            name === "JSearch"
              ? "https://www.openwebninja.com/api/jsearch"
              : "https://developer.adzuna.com/overview"
          }
        >
          Get credentials ↗
        </a>
      </div>
      <p>
        {name === "JSearch"
          ? "Test JSearch checks only one page (up to 10 jobs). Use a direct OpenWeb Ninja key. RapidAPI keys use a different service. Google for Jobs may include LinkedIn, Indeed, Glassdoor and ZipRecruiter. Coverage varies."
          : "Search Adzuna’s US listings using your app ID and app key. Check full requirements on the original listing."}
      </p>
      <label className="check">
        <input
          type="checkbox"
          checked={!!v[name]}
          onChange={(e) => set({ ...v, [name]: e.target.checked })}
        />
        Include {name} in private searches
      </label>
      <p className={info?.ready ? "mint" : ""}>
        {info?.ready ? "Credentials stored" : "Credentials required"} ·{" "}
        {info?.today ?? 0}{" "}
        {name === "JSearch" ? "credits reserved" : "requests"} today ·{" "}
        {info?.period ?? 0} in 31 days
      </p>
      {name === "JSearch" ? (
        <JSearchLimits v={v} set={set} />
      ) : (
        <AdzunaLimits v={v} set={set} />
      )}
      <div className="expandedPlan">
        <label className="check">
          <input
            type="checkbox"
            checked={v[name + "Expanded"]}
            onChange={(e) =>
              set({ ...v, [name + "Expanded"]: e.target.checked })
            }
          />
          Expanded {name}
        </label>
        <p>
          {name === "JSearch"
            ? "Search multiple IT specialties and automatically follow available pages."
            : "Rotate IT specialties one page per request. A full £8 plan refresh takes at least three minutes."}{" "}
          A refresh can use the entire daily budget, including scheduled runs.
        </p>
        {v[name + "Expanded"] && (
          <>
            {name === "JSearch" && (
              <>
                <label>
                  JSearch pages per request
                  <select
                    value={v.JSearchBatchPages}
                    onChange={(e) =>
                      set({ ...v, JSearchBatchPages: Number(e.target.value) })
                    }
                  >
                    {Array.from({ length: 20 }, (_, i) => i + 1)
                      .reverse()
                      .map((n) => (
                        <option value={n} key={n}>
                          {n} {n === 1 ? "page" : "pages"} · up to {n * 10} jobs
                        </option>
                      ))}
                  </select>
                </label>
                <p className="hint">
                  Each page costs one credit. If a large request returns just 10
                  jobs, JobForge switches to single pages for the rest of that
                  refresh. Choose 1 page to use one credit at a time from the
                  start.
                </p>
                <p>
                  At your daily limit, up to{" "}
                  {Number(v.JSearchDaily * 10).toLocaleString("en-US")} listings
                  could be returned before filtering, duplicates and rolling
                  limits. Save settings, then use Private Jobs → Refresh feeds.
                </p>
              </>
            )}
            <p>
              JobForge targets half the available budget for{" "}
              {name === "JSearch"
                ? "today’s postings"
                : "postings from the past day"}{" "}
              and half for history. Unused requests move to active searches. A
              typed location limits all searches to that area.
            </p>
            <Fields
              v={v}
              set={set}
              fields={
                name +
                "Topics:" +
                (name === "JSearch"
                  ? "Additional IT searches"
                  : "Adzuna IT searches") +
                " (one per line, up to 12):area"
              }
            />
            <p>
              Leave Search jobs empty to rotate these topics and your default
              keywords. Enter a keyword to search only that term.
            </p>
          </>
        )}
      </div>
      {name === "Adzuna" && (
        <>
          <Fields
            v={v}
            set={set}
            fields="AdzunaPageSize:Adzuna results per request (1–500):number"
          />
          {!v.AdzunaExpanded && (
            <>
              <label className="check">
                <input
                  type="checkbox"
                  checked={v.AdzunaRecentFirst}
                  onChange={(e) =>
                    set({ ...v, AdzunaRecentFirst: e.target.checked })
                  }
                />
                Prioritize Adzuna postings from the past day
              </label>
              {v.AdzunaRecentFirst && (
                <>
                  <p>
                    Recent pages restart daily. Keep some requests for older
                    results even when there are many new listings.
                  </p>
                  <Fields
                    v={v}
                    set={set}
                    fields="AdzunaHistoryReserve:Adzuna requests to reserve for history per refresh (0–20):number"
                  />
                </>
              )}
            </>
          )}
        </>
      )}
      {!v[name + "Expanded"] &&
        (name === "JSearch" || v.AdzunaRecentFirst || !v.singleApiRequest) && (
          <Fields
            v={v}
            set={set}
            fields={
              name +
              "Pages:" +
              name +
              " pages per refresh:select:" +
              Array.from({ length: 20 }, (_, i) => i + 1).join(",")
            }
          />
        )}
      <p>
        {name === "JSearch"
          ? "Each page contains up to 10 jobs and costs one credit. JobForge reserves the requested credits before sending, including failed or short responses. Your remaining limits can reduce the batch."
          : "JobForge requests 50 results by default. Your Adzuna plan may cap results or reject larger sizes. A smaller value can resolve a page-size error."}
      </p>
      <p>
        These limits only control JobForge.{" "}
        <a
          className="link"
          target="_blank"
          rel="noreferrer"
          href={
            name === "JSearch"
              ? "https://www.openwebninja.com/api/jsearch#pricing"
              : "https://developer.adzuna.com/login"
          }
        >
          View {name} plans and limits ↗
        </a>
      </p>
      {name === "JSearch" && !v.JSearchExpanded && (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={v.JSearchRecentFirst}
              onChange={(e) =>
                set({ ...v, JSearchRecentFirst: e.target.checked })
              }
            />
            Prioritize today’s JSearch postings
          </label>
          {v.JSearchRecentFirst && (
            <>
              <p>
                Check today’s listings in batches of up to five pages. Use the
                remaining credits for one request from your saved all-dates
                search. Completed daily searches reset tomorrow.
              </p>
              <Fields
                v={v}
                set={set}
                fields="JSearchHistoryReserve:Credits to reserve for history per refresh (0–20):number"
              />
              <p className="hint">
                Zero lets today’s listings use the entire budget. Reserve
                credits to keep older searches moving on busy days.
              </p>
              {Math.min(v.JSearchPages, v.JSearchDaily, v.JSearchPeriod) > 0 &&
                (v.JSearchHistoryReserve >=
                Math.min(v.JSearchPages, v.JSearchDaily, v.JSearchPeriod) ? (
                  <p>
                    History can use your full budget. Lower the reserve to check
                    today’s jobs first.
                  </p>
                ) : Math.min(v.JSearchPages, v.JSearchDaily, v.JSearchPeriod) <=
                    5 && !v.JSearchHistoryReserve ? (
                  <p>
                    One batch can use your entire budget. Reserve one credit for
                    history to run both searches.
                  </p>
                ) : null)}
            </>
          )}
        </>
      )}
      <Fields
        v={secret}
        set={edit}
        fields={
          (name === "Adzuna" ? "appId:Adzuna app ID:password|" : "") +
          "key:" +
          name +
          " API key:password"
        }
      />
      <div className="toolbar">
        <button
          className="btn"
          disabled={
            !secret.key?.trim() || (name === "Adzuna" && !secret.appId?.trim())
          }
          onClick={() =>
            run(
              async () => {
                await request("providers/" + name, secret);
                edit({});
                await refresh();
              },
              name +
                " credentials stored. Save settings to apply source changes.",
              false,
            )
          }
        >
          Save {name} credentials
        </button>
        {info?.ready && (
          <button
            className="btn"
            onClick={() => {
              if (
                confirm(
                  "Test " +
                    name +
                    " with your saved search defaults? This uses one API request and does not import jobs.",
                )
              )
                run(
                  async () => {
                    setResult("Testing…");
                    try {
                      setResult(
                        (await request("providers/" + name + "/test", {}))
                          .message,
                      );
                    } catch (e) {
                      setResult("Could not complete the test.");
                      throw e;
                    }
                    await refresh();
                  },
                  "",
                  false,
                );
            }}
          >
            Test {name}
          </button>
        )}
        {result && (
          <p role="status">
            {name} · {result}
          </p>
        )}
        {info?.ready && (
          <button
            className="link danger"
            onClick={() => {
              if (confirm("Remove stored " + name + " credentials?"))
                run(
                  async () => {
                    await request("providers/" + name, undefined, "DELETE");
                    await refresh();
                  },
                  "Credentials removed",
                  false,
                );
            }}
          >
            Remove key
          </button>
        )}
      </div>
    </section>
  );
}
type HistoryPage = {
  items: Data[];
  total: number;
  page: number;
  through?: number;
};
// Fetch history in pages so older runs remain reachable without loading them into every
// dashboard snapshot.
function ActivityLogs({ history }: { history: Data[] }) {
  const [query, setQuery] = useState<{
    page: number;
    imports: boolean;
    through?: number;
  }>({ page: 1, imports: false });
  const [data, setData] = useState<HistoryPage>();
  const [error, setError] = useState("");
  const size = 25;
  useEffect(() => {
    let stale = false;
    setError("");
    if (hosted) {
      const rows = query.imports
        ? history
        : history.filter(
            (row) => !row.message.startsWith("Job imported from "),
          );
      const start = (query.page - 1) * size;
      setData({
        page: query.page,
        total: rows.length,
        items: rows.slice(start, start + size),
      });
    } else {
      const params = new URLSearchParams({
        page: String(query.page),
        size: String(size),
        imports: String(query.imports),
      });
      if (query.through !== undefined)
        params.set("through", String(query.through));
      request("activity?" + params)
        .then((result) => {
          if (!stale) setData(result);
        })
        .catch((e) => {
          if (!stale) setError(e.message);
        });
    }
    return () => {
      stale = true;
    };
  }, [query, history]);
  const page = data?.page || 1,
    total = data?.total || 0,
    last = Math.max(1, Math.ceil(total / size));
  function change(next: number) {
    setQuery({ ...query, page: next, through: data?.through });
    window.scrollTo(0, 0);
  }
  const controls = (position: string) => (
    <nav className="logNav" aria-label={"Activity pages " + position}>
      <button className="btn" disabled={page === 1} onClick={() => change(1)}>
        First
      </button>
      <button
        className="btn"
        disabled={page === 1}
        onClick={() => change(page - 1)}
      >
        Previous
      </button>
      <span aria-live="polite">
        Page {page} of {last}
      </span>
      <button
        className="btn"
        disabled={page === last}
        onClick={() => change(page + 1)}
      >
        Next
      </button>
      <button
        className="btn"
        disabled={page === last}
        onClick={() => change(last)}
      >
        Last
      </button>
    </nav>
  );
  return (
    <section className="card pane logHistory">
      <div className="between">
        <h2>
          {data && total
            ? `${(page - 1) * size + 1}–${Math.min(total, page * size)} of ${total} entries`
            : "Activity history"}
        </h2>
        <div className="toolbar">
          {!hosted && (
            <label className="check">
              <input
                type="checkbox"
                checked={query.imports}
                onChange={(e) =>
                  setQuery({ page: 1, imports: e.target.checked })
                }
              />{" "}
              Show old individual imports
            </label>
          )}
          <button
            className="btn"
            onClick={() => setQuery({ page: 1, imports: query.imports })}
          >
            Refresh
          </button>
        </div>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !data ? (
        <p>Loading activity…</p>
      ) : !total ? (
        <p>No activity to show.</p>
      ) : (
        <>
          {last > 1 && controls("above")}
          {data.items.map((a) => (
            <div className="result" key={a.id}>
              <span>{a.message}</span>
              <small>{new Date(a.stamp).toLocaleString()}</small>
            </div>
          ))}
          {last > 1 && controls("below")}
        </>
      )}
    </section>
  );
}

// Assemble configuration panels and route submitted changes to the appropriate settings or
// provider endpoint.
export function Settings({ state, run, page, go }: Context & { page: string }) {
  const [startupPending, changeStartup] = useState<boolean>();
  const [v, set] = useState(state.settings),
    [models, M] = useState<string[]>([]),
    [token, P] = useState(""),
    [cred, U] = useState<Data>({ email: "", key: "" }),
    [status, L] = useState("Checking Ollama…");
  const chooseWriter = (model: string) => {
    const installed = models.includes(model);
    if (
      !installed &&
      !confirm(
        "Download " +
          model +
          " through Ollama? This needs internet access and about " +
          (model.endsWith("7b") ? "4.7" : "1.9") +
          " GB of storage. No resume or job text is sent.",
      )
    )
      return;
    run(async () => {
      if (!installed)
        await request("models/install?model=" + encodeURIComponent(model), {});
      const list = await request("models");
      M(list);
      if (!list.includes(model))
        throw Error(
          "Model unavailable. Restart Ollama and detect models again.",
        );
      const next = { ...v, model, context: 4096, temperature: 0.2 };
      await request("settings", next);
      set(next);
      L("Local writing enabled with " + model);
    }, "Local writing enabled");
  };
  const [providers, PInfo] = useState<Data>({});
  const reloadProviders = async () => PInfo(await request("providers"));
  const detect = () =>
    request("models")
      .then((x) => {
        M(x);
        L(x.length + " local models available");
      })
      .catch((e) => L(e.message));
  useEffect(() => {
    if (page === "AI Model Settings") detect();
    if (!hosted && page === "Job Source Settings")
      run(reloadProviders, "", false);
  }, []);
  const save = (
    <button
      className="btn primary"
      disabled={
        page === "Job Source Settings" &&
        !hosted &&
        (!validLimit(v.JSearchDaily) ||
          !validLimit(v.JSearchPeriod) ||
          !validAdzuna(v))
      }
      onClick={() => run(() => request("settings", v), "Settings saved")}
    >
      <Save />
      Save settings
    </button>
  );
  if (hosted && page === "Settings")
    return (
      <div className="two">
        <small className="versionInfo">JobForge v{version}</small>
        <JobManagement run={run} jobs={state.jobs} />
        <ExpirationControls
          settings={state.settings}
          run={run}
          saved={(patch) => set({ ...v, ...patch })}
        />
        <section className="card pane">
          <h2>Browser workspace</h2>
          <p>
            Your files and profile are stored in this browser on this device.
            Clearing site data removes them. The Windows app has separate
            storage.
          </p>
          <Fields v={v} set={set} fields="minimum:Pay preference ($):number" />
          <h2>Match weights</h2>
          <Fields
            v={v.weights}
            set={(weights) => set({ ...v, weights })}
            fields={Object.keys(v.weights)
              .filter((x) => x !== "Location")
              .map((k) => k + ":" + k + ":number")
              .join("|")}
          />
          {save}
          <button
            className="btn"
            onClick={() => run(() => request("backup"), "", false)}
          >
            Export records as JSON
          </button>
          <button
            className="link danger"
            onClick={() => {
              if (
                prompt(
                  "Erase this browser’s profiles, jobs, documents and original files? Type DELETE to confirm.",
                ) === "DELETE"
              )
                run(async () => {
                  await request("data?confirm=DELETE", undefined, "DELETE");
                  go("Overview");
                }, "Cleared");
            }}
          >
            Erase browser data
          </button>
        </section>
        <section className="card pane">
          <h2>JobForge for Windows</h2>
          <p>
            Use the Windows app for JSearch, Adzuna, USAJOBS, scheduled
            searches, Ollama and direct posting imports from Firefox. Extract
            the ZIP to a private writable folder and run START_JOBFORGE.bat.
            Open localhost:3000 on your PC.
          </p>
          <a href="/JobForge-Windows.zip" download className="btn primary">
            <Download />
            Download for Windows
          </a>
        </section>
      </div>
    );
  if (page === "Activity Logs")
    return <ActivityLogs history={state.activity} />;
  if (page === "Browser Extension")
    return (
      <section className="card pane">
        <h2>Firefox Assistant · v{version}</h2>
        <p className={state.paired ? "mint" : "warn"}>
          {state.paired
            ? "Pairing key issued. Use Test saved connection in Firefox to verify it."
            : "No active pairing key. Generate one below."}
        </p>
        <p>
          Job imports work in all modes.{" "}
          {state.settings.autonomy !== "Advanced assisted"
            ? "Reviewed autofill requires Advanced assisted in Settings."
            : !state.profiles[0]?.verified
              ? "Verify your master resume to enable autofill."
              : "Reviewed autofill is enabled."}
        </p>
        <p>
          For automatic description updates, pair Firefox and expand Automatic
          description updates in the toolbar popup. Enable common sites or just
          the current site. Open a saved posting on that site. A check mark on
          the toolbar confirms an update. Close and reopen the job to review
          changes. No forms are submitted.
        </p>
        <p>
          Load extension/manifest.json from Firefox’s about:debugging → This
          Firefox → Load Temporary Add-on. Pair the popup with a key below.
          After updating JobForge, click Reload beside the add-on. After
          restarting Firefox, load the temporary add-on again.
        </p>
        <p>
          Verify Firefox autofill records in Master Resume. Enable Advanced
          assisted in Settings. On an employer page open the toolbar popup and
          choose Open application sidebar. Connect, select the saved job and
          review each page. Allow this site enables step detection across page
          loads. Download approved attachments from the sidebar. Upload and
          submit manually.
        </p>
        {state.preview ? (
          <p className="warn">
            Install JobForge on your PC to pair Firefox with localhost.
          </p>
        ) : (
          <div className="toolbar">
            <button
              className="btn primary"
              onClick={() =>
                run(async () => {
                  L("");
                  P(await request("pair", {}));
                })
              }
            >
              {state.paired ? "Replace" : "Generate"} pairing key
            </button>
            {state.paired && (
              <button
                className="btn"
                onClick={() =>
                  run(async () => P(await request("pair?revoke=true", {})))
                }
              >
                Revoke
              </button>
            )}
          </div>
        )}
        {token && (
          <div className="toolbar">
            <input
              type="password"
              aria-label="Firefox pairing key"
              readOnly
              value={token}
              onClick={(e) => e.currentTarget.select()}
            />
            <button
              className="btn"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(token);
                  L(
                    "Key copied. Paste it into the Firefox toolbar popup and choose Pair.",
                  );
                } catch {
                  L("Select the key and press Ctrl+C to copy it.");
                }
              }}
            >
              Copy pairing key
            </button>
            {status !== "Checking Ollama…" && (
              <small role="status">{status}</small>
            )}
          </div>
        )}
      </section>
    );
  if (page === "AI Model Settings")
    return (
      <section className="card pane">
        <h2>Local Ollama inference</h2>
        <p>{status}</p>
        <button className="link" onClick={detect}>
          <RotateCw size={16} />
          Detect models
        </button>
        <p>
          The Windows launcher starts Ollama and sets up Qwen on first use. If
          setup failed, install{" "}
          <a
            href="https://ollama.com/download/windows"
            className="mint"
            target="_blank"
            rel="noreferrer"
          >
            Ollama for Windows
          </a>{" "}
          and restart JobForge. Set OLLAMA_NO_CLOUD=1 and restart Ollama to
          disable its cloud features. JobForge sends writing requests only to
          Ollama on this computer.
        </p>
        <h2>Local writing</h2>
        <p>
          For the RTX 4060 Ti with 8 GB VRAM, start with Qwen 2.5 7B at 4,096
          tokens. Choose 3B if video memory is tight. The first download
          requires internet. These buttons select and save the model.
        </p>
        {!state.preview && (
          <div className="toolbar">
            {["qwen2.5:7b", "qwen2.5:3b"].map((m) => (
              <button
                key={m}
                className={"btn " + (m.endsWith("7b") ? "primary" : "")}
                onClick={() => chooseWriter(m)}
              >
                {models.includes(m) ? "Use" : "Download and use"} {m}
              </button>
            ))}
          </div>
        )}
        <p>
          Generate a new cover letter or regenerate an existing draft. Ollama
          also writes resume summaries and suggests experience bullet edits in
          Balanced and Aggressive modes. Conservative mode preserves the
          original summary. Review every claim against the cited profile
          excerpts. When generation fails, JobForge labels the local template
          fallback.
        </p>
        <label>
          Local model
          <select
            value={v.model}
            onChange={(e) => set({ ...v, model: e.target.value })}
          >
            <option value="">Built-in Model2Vec and templates</option>
            {Array.from(new Set([...models, v.model]))
              .filter(Boolean)
              .map((m) => (
                <option key={m}>{m}</option>
              ))}
          </select>
        </label>
        <Fields
          v={v}
          set={set}
          fields="temperature:Temperature (0–1):number|context:Context (2048–16384):number"
        />
        {save}
      </section>
    );
  if (page === "Job Source Settings")
    return (
      <div className="two">
        <section className="card pane">
          <h2>Public job feeds</h2>
          <p>
            JobForge collects IT postings without checking your resume or
            limiting pay, location or seniority. Filter results in Private Jobs
            and Federal Jobs.
          </p>
          <label className="check">
            <input
              type="checkbox"
              checked={v.autoFeeds}
              onChange={(e) => set({ ...v, autoFeeds: e.target.checked })}
            />
            Refresh feeds automatically while the desktop service runs
          </label>
          <button
            className="link"
            onClick={() =>
              set({
                ...v,
                boards: Array.from(
                  new Set(
                    [...v.boards.split("\n"), ...Object.keys(boards)].filter(
                      Boolean,
                    ),
                  ),
                ).join("\n"),
              })
            }
          >
            Add all six starter boards
          </button>
          {/* Change only the source list draft. The scheduler still respects
              the provider pause, saved credentials and auto-refresh setting. */}
          <button
            className="link"
            onClick={() => {
              const lines = new Set<string>(
                v.boards
                  .split("\n")
                  .map((line: string) => line.trim())
                  .filter(Boolean),
              );
              for (const code of Object.keys(federalSeries))
                lines.add("USAJOBS " + code);
              set({ ...v, boards: [...lines].join("\n") });
            }}
            style={{ display: "block", marginTop: 8 }}
          >
            Add all five USAJOBS IT series
          </button>
          <details>
            <summary>Optional match preferences</summary>
            <Fields
              v={v}
              set={set}
              fields="base:Home city and state|radius:Radius in miles:number|extras:Additional cities:full|minimum:Minimum annual salary ($):number"
            />
            <label className="check">
              <input
                type="checkbox"
                checked={v.remote}
                onChange={(e) => set({ ...v, remote: e.target.checked })}
              />
              Include US remote jobs
            </label>
          </details>
          <h3>Enabled board providers</h3>
          <p>
            Uncheck a provider to pause its feeds while keeping your source
            list. Each employer board also needs a line in Sources.
          </p>
          {["Greenhouse", "Lever", "Ashby", "SmartRecruiters", "USAJOBS"].map(
            (provider) => (
              <label className="check" key={provider}>
                <input
                  type="checkbox"
                  checked={!v.pausedFeeds.includes(provider)}
                  onChange={(e) =>
                    set({
                      ...v,
                      pausedFeeds: e.target.checked
                        ? v.pausedFeeds.filter((n: string) => n !== provider)
                        : [...v.pausedFeeds, provider],
                    })
                  }
                />
                {provider}
              </label>
            ),
          )}
          <p>
            Enter one provider and board slug per line, such as Greenhouse okta,
            Lever palantir, Ashby vanta, SmartRecruiters AristaNetworks or
            USAJOBS 2210. For other sites, use the Firefox import or Add job.
          </p>
          <Fields
            v={v}
            set={set}
            fields="boards:Sources:area|interval:Schedule interval in hours:number"
          />
          <p>
            Use Assisted mode to collect jobs without automatic document
            preparation. Save your changes below.
          </p>
          {save}
        </section>
        <section className="card pane">
          <h2>USAJOBS credentials</h2>
          <p>
            {providers.USAJOBS?.ready
              ? "Credentials stored"
              : "Credentials required"}
            .{" "}
            <a
              className="link"
              target="_blank"
              rel="noreferrer"
              href="https://developer.usajobs.gov/"
            >
              Get a federal API key ↗
            </a>
          </p>
          <p>
            JSearch excludes USAJOBS. Federal Jobs uses the official API and
            defaults to 2210 when no federal feeds are saved. For scheduled
            searches, add the series above, enable USAJOBS and automatic
            refresh, then save.
          </p>
          <p>Stored in Windows Credential Manager.</p>
          {state.preview ? (
            <p>Configure on your Windows PC.</p>
          ) : (
            <>
              <Fields
                v={cred}
                set={U}
                fields="email:Account email|key:API key:password"
              />
              <button
                className="btn"
                onClick={() =>
                  run(async () => {
                    await request("credentials", cred);
                    await reloadProviders();
                    U({ key: "", email: "" });
                  }, "Saved")
                }
              >
                Save credentials
              </button>
            </>
          )}
          {providers.USAJOBS?.ready && (
            <button
              className="link danger"
              onClick={() => {
                if (confirm("Remove stored USAJOBS credentials?"))
                  run(
                    async () => {
                      await request("providers/USAJOBS", undefined, "DELETE");
                      await reloadProviders();
                    },
                    "Credentials removed",
                    false,
                  );
              }}
            >
              Remove USAJOBS credentials
            </button>
          )}
          <h2>Private search defaults</h2>
          <p>
            When you refresh, the search and location fields override these
            defaults. A saved home state takes priority over the default
            location until you remove it. Only query and location information
            goes to the enabled search APIs. Your resume stays local.
          </p>
          <Fields
            v={v}
            set={set}
            fields="apiQuery:Default keywords|apiLocation:Default location (optional)"
          />
          <label className="check">
            <input
              type="checkbox"
              checked={v.scheduleApis}
              onChange={(e) => set({ ...v, scheduleApis: e.target.checked })}
            />
            Also include enabled private APIs in automatic refreshes
          </label>
          {(!(v.AdzunaExpanded || v.AdzunaRecentFirst) ||
            !(v.JSearchExpanded || v.JSearchRecentFirst)) && (
            <label className="check">
              <input
                type="checkbox"
                checked={v.singleApiRequest}
                onChange={(e) =>
                  set({ ...v, singleApiRequest: e.target.checked })
                }
              />
              {v.JSearchRecentFirst || v.JSearchExpanded
                ? "One Adzuna request per refresh"
                : v.AdzunaRecentFirst || v.AdzunaExpanded
                  ? "One JSearch request per refresh"
                  : "One request per API per refresh"}
            </label>
          )}
          <p>
            Expanded searches and recent-first searches use their own page
            budgets. For standard searches, uncheck the single-request option to
            follow additional pages. Tests use one request and leave saved
            positions unchanged.
          </p>
        </section>
        {!state.preview &&
          ["JSearch", "Adzuna"].map((name) => (
            <SearchProvider
              key={name}
              {...{ name, v, set, run }}
              info={providers[name]}
              refresh={reloadProviders}
            />
          ))}
        <div>{save}</div>
      </div>
    );
  return (
    <div className="two">
      <small className="versionInfo">JobForge v{version}</small>
      <JobManagement run={run} jobs={state.jobs} />
      <ExpirationControls
        settings={state.settings}
        run={run}
        saved={(patch) => set({ ...v, ...patch })}
      />
      <section className="card pane">
        <h2>Workflow</h2>
        <Select
          label="Autonomy"
          value={v.autonomy}
          set={(autonomy) => set({ ...v, autonomy })}
          values={[
            "Manual",
            "Assisted",
            "Semi-autonomous",
            "Advanced assisted",
          ]}
        />
        <p>
          Control scheduled imports in Job Source Settings. Manual and Assisted
          keep drafting on demand. Semi-autonomous and Advanced assisted allow
          automatic drafting for existing and new matches. Set the toggle and
          daily limit in Recommended Jobs. Partial Adzuna descriptions are
          excluded. Advanced assisted also enables reviewed Firefox autofill.
          You always submit manually.
        </p>
        <h2>Document writing</h2>
        <Select
          label="Default cover letter style"
          value={v.letterTone || "Automatic"}
          set={(letterTone) => set({ ...v, letterTone })}
          values={[
            "Automatic",
            "Professional",
            "Conversational",
            "Confident",
            "Technical",
            "Concise",
            "Formal federal",
          ]}
        />
        <p>
          Automatic uses professional wording for private positions and formal
          wording for federal positions. Change individual letters in Cover
          Letter Studio. Existing drafts keep their style.
        </p>
        <label className="check">
          <input
            type="checkbox"
            checked={v.advancedReview ?? true}
            onChange={(e) => set({ ...v, advancedReview: e.target.checked })}
          />
          Second Ollama editing pass
        </label>
        <p>
          Refine new cover letters and resume summaries against the posting and
          verified examples. Uses another local model call when Ollama is
          enabled. Review all claims before sharing.
        </p>
        <h2>Match weights</h2>
        <Fields
          v={v.weights}
          set={(weights) => set({ ...v, weights })}
          fields={Object.keys(v.weights)
            .map((k) => k + ":" + k + ":number")
            .join("|")}
        />
        {!hosted && state.desktop && (
          <section
            className="inset jobAlerts"
            aria-label="Windows notifications"
          >
            <h2>Windows notifications</h2>
            <label className="check">
              <input
                type="checkbox"
                checked={v.jobNotifications}
                onChange={(e) =>
                  set({ ...v, jobNotifications: e.target.checked })
                }
              />
              Notify me about new jobs
            </label>
            <div className="alertSectors">
              <label className="check">
                <input
                  type="checkbox"
                  disabled={!v.jobNotifications}
                  checked={v.notifyPrivate}
                  onChange={(e) =>
                    set({ ...v, notifyPrivate: e.target.checked })
                  }
                />
                Private jobs
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  disabled={!v.jobNotifications}
                  checked={v.notifyFederal}
                  onChange={(e) =>
                    set({ ...v, notifyFederal: e.target.checked })
                  }
                />
                Federal jobs
              </label>
            </div>
            <p aria-live="polite">
              {!v.jobNotifications || (!v.notifyPrivate && !v.notifyFederal)
                ? "Job alerts are off. Searches will continue as scheduled."
                : "Get one summary after a manual or scheduled search finds new jobs in the selected categories."}{" "}
              Choose Save settings to apply.
            </p>
          </section>
        )}
        {save}
      </section>
      <section className="card pane">
        {!hosted && state.desktop && (
          <>
            <h2>Windows startup</h2>
            <label className="check">
              <input
                type="checkbox"
                checked={startupPending ?? !!state.desktop.startup}
                disabled={
                  state.desktop.startup === null || startupPending !== undefined
                }
                onChange={async (e) => {
                  const enabled = e.target.checked;
                  changeStartup(enabled);
                  await run(
                    () => request("desktop/startup", { enabled }),
                    enabled
                      ? "JobForge will start at sign-in"
                      : "Automatic startup disabled",
                  );
                  changeStartup(undefined);
                }}
              />
              Start JobForge with Windows
            </label>
            <p>
              {state.desktop.startup === null
                ? "Windows Startup folder unavailable. Check folder permissions."
                : "Applies immediately. JobForge starts in the system tray when you sign in. Click its icon to open the app, or close this tab to leave scheduled searches running."}
            </p>
            <p>
              Use the power button at the top right or right-click the tray icon
              to stop JobForge.
            </p>
          </>
        )}
        <h2>Workspace data</h2>
        <p>
          {state.preview
            ? "This cloud preview contains fictional records. Use the Windows installation for personal information."
            : "Your records are stored on this computer. Keep exported backups private."}
        </p>
        {state.preview && state.demo && (
          <button
            className="btn primary"
            onClick={() =>
              run(() => request("release", undefined, "GET", true), "", false)
            }
          >
            <Download />
            Download for Windows
          </button>
        )}
        <button
          className="btn"
          onClick={() =>
            run(() => request("backup", undefined, "GET", true), "", false)
          }
        >
          <Download />
          Export backup
        </button>
        <p>
          <button
            className="link danger"
            onClick={() => {
              if (
                prompt(
                  "Permanently erase jobs, files, answers, versions and settings? Type DELETE to confirm.",
                ) === "DELETE"
              )
                run(async () => {
                  await request("data?confirm=DELETE", undefined, "DELETE");
                  go("Overview");
                }, "Workspace cleared");
            }}
          >
            Delete workspace data
          </button>
        </p>
        {["Job Source Settings", "AI Model Settings", "Browser Extension"].map(
          (x) => (
            <button className="result" key={x} onClick={() => go(x)}>
              {x}
              <ArrowRight size={16} />
            </button>
          ),
        )}
      </section>
    </div>
  );
}
