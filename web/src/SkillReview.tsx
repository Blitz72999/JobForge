// Review local model suggestions against the resume passages returned with them. The parent
// Profile form owns the unsaved skills.
import { useState } from "react";
import { request, type Data } from "./api";
import { matchingSkills } from "./localMatch";

type Finding = {
  skill: string;
  explanation: string;
  evidence: { source: string; text: string }[];
};
type Result = { suggestions: Finding[]; reviewed: number; total: number };

// Build the review input from the current form so edits made since the last save can be
// considered.
export function reviewSource(p: Data) {
  return {
    experience: p.experience,
    roles: p.roles,
    projects: p.projects,
    summary: p.summary,
    federal: p.federal,
    education: p.education,
    certifications: p.certifications,
  };
}

export function SkillReview({
  profile,
  model,
  add,
}: {
  profile: Data;
  model: string;
  add: (skill: string) => void;
}) {
  const [busy, wait] = useState(false);
  const [result, show] = useState<Result>();
  const [error, fail] = useState("");
  const [edits, edit] = useState<Record<string, string>>({});
  const known = matchingSkills(profile.skills);
  const pending =
    result?.suggestions.filter((x) => !known.has(x.skill.toLowerCase())) || [];
  function dismiss(skill: string) {
    if (result)
      show({
        ...result,
        suggestions: result.suggestions.filter((x) => x.skill !== skill),
      });
  }
  // Request evidence-backed suggestions and keep the response available for individual
  // decisions.
  async function review() {
    wait(true);
    fail("");
    edit({});
    show(undefined);
    try {
      show(
        await request("profile/skill-review", {
          ...reviewSource(profile),
          skills: profile.skills,
        }),
      );
    } catch (e) {
      fail(e instanceof Error ? e.message : "Local review failed. Try again.");
    } finally {
      wait(false);
    }
  }
  return (
    <section className="card pane aiSkills">
      <h2>Local AI skill review</h2>
      <p>
        Check each suggestion against your resume.{" "}
        <strong>Save a verified version after adding skills</strong> to update
        your matches.
      </p>
      {model ? (
        <>
          <button className="btn primary" disabled={busy} onClick={review}>
            {busy
              ? "Reviewing resume…"
              : result
                ? "Review again"
                : "Review skills with Ollama"}
          </button>
          <p className="hint" role="status">
            {busy
              ? "Running locally. Stay on this page until the review finishes."
              : result
                ? "Reviewed " +
                  result.reviewed +
                  " of " +
                  result.total +
                  " resume excerpts. " +
                  (pending.length
                    ? pending.length + " to review."
                    : "No pending suggestions.")
                : "Local model · " + model}
          </p>
        </>
      ) : (
        <p className="hint">
          Select an installed model in AI Model Settings to enable this review.
        </p>
      )}
      {error && (
        <p role="alert" className="warn">
          {error}
        </p>
      )}
      {pending.map((x) => {
        const name = (edits[x.skill] ?? x.skill).trim();
        const duplicate = known.has(name.toLowerCase());
        const valid = name.length > 1 && !/[,;|•\n]/.test(name) && !duplicate;
        return (
          <article className="inset" key={x.skill}>
            <span className="proposalLabel">Suggested skill</span>
            <h3 className="proposedSkill">{name || x.skill}</h3>
            <strong className="reviewLabel">
              Why this skill was suggested
            </strong>
            <p>{x.explanation}</p>
            <strong className="reviewLabel">Evidence from your resume</strong>
            {x.evidence.map((q, i) => (
              <blockquote key={i}>
                <strong>{q.source}</strong>
                <br />
                {q.text}
              </blockquote>
            ))}
            {edits[x.skill] !== undefined && (
              <label>
                Skill name
                <input
                  value={edits[x.skill]}
                  maxLength={70}
                  onChange={(e) =>
                    edit({ ...edits, [x.skill]: e.target.value })
                  }
                />
              </label>
            )}
            {!valid && (
              <p className="hint">
                {duplicate
                  ? "Already covered by your skills."
                  : "Enter a single skill."}
              </p>
            )}
            <div className="toolbar">
              <button
                className="btn primary"
                disabled={!valid}
                onClick={() => {
                  add(name);
                  dismiss(x.skill);
                }}
              >
                Add skill to draft
              </button>
              <button
                className="btn"
                onClick={() => edit({ ...edits, [x.skill]: x.skill })}
              >
                {edits[x.skill] === undefined ? "Edit" : "Reset name"}
              </button>
              <button className="btn" onClick={() => dismiss(x.skill)}>
                Reject
              </button>
            </div>
          </article>
        );
      })}
    </section>
  );
}
