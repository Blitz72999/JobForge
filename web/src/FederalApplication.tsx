// Show the same submission cue in search results and application review.
// Interpret only the agency's How to Apply section. A contact address alone
// is not a direction to send a resume, and the app never sends email.
import type { Job } from "./api";

function route(text: string) {
  const clauses = text.replace(/\s+/g, " ").split(/(?<=[.!?;])\s+/);
  for (const line of clauses) {
    if (
      /\b(do not|don't|cannot|will not|not accepted|not accept|not permitted|no e-?mail|not be accepted|questions?|for (?:more|additional) information|inquiries|assistance|accommodation|technical difficulties|confirmation|receipt|notifications?|if you are unable)\b/i.test(
        line,
      )
    )
      continue;
    const materials =
      /\b(r[eé]sum[eé]s?|applications?|packages?|cv|documents?|materials?)\b/i.test(
        line,
      );
    const email = /\be-?mail(?:ed|ing)?\b|[\w.+-]+@[\w.-]+\.[a-z]{2,}/i.test(
      line,
    );
    const delivery =
      /\b(submit(?:ted)?|send|sent|forward(?:ed)?|apply|transmit)\b/i.test(
        line,
      ) ||
      /\be-?mail(?:ed|ing)?\s+(?:your|a|the|completed|all|required|to|resum|application|documents)|\bby e-?mail\b/i.test(
        line,
      );
    if (
      email &&
      delivery &&
      (materials || /\b(to apply|apply by|apply via)\b/i.test(line)) &&
      !/\b(your e-?mail address|e-?mail notification|receive an? e-?mail|e-?mail (?:will be sent|confirming)|contact (?:us|the agency))\b/i.test(
        line,
      )
    )
      return "Email application";
  }
  if (
    /\b(do not apply (?:through|via|on) usajobs|applications? (?:will )?not (?:be )?accepted (?:through|via|on) usajobs|apply (?:directly|by (?:mail|fax))|submit (?:your )?application (?:by (?:mail|fax)|directly))\b/i.test(
      text,
    )
  )
    return "Direct application";
  return "";
}
export function FederalApplication({
  job,
  compact = false,
}: {
  job: Job;
  compact?: boolean;
}) {
  if (job.source !== "USAJOBS") return null;
  const instructions = job.howToApply || "";
  const label = route(instructions);
  if (compact)
    return label ? (
      <span className="descriptionStatus review">{label}</span>
    ) : null;
  return (
    <section className={"federalApply inset" + (label ? " flagged" : "")}>
      <h3>{label || "How to apply"}</h3>
      {label && (
        <p>
          Check the agency’s submission instructions, subject line and
          attachments before applying. Verify the destination on the original
          announcement.
        </p>
      )}
      <details open={!!label}>
        <summary>{label ? "How to apply" : "Application instructions"}</summary>
        <p>
          {instructions ||
            "Application instructions unavailable. Check the original USAJOBS announcement."}
        </p>
      </details>
      <details open={!!label}>
        <summary>Required documents</summary>
        <p>
          {job.documents ||
            "Check the original announcement for the document checklist."}
        </p>
      </details>
      {job.url && (
        <a className="link" href={job.url} target="_blank" rel="noreferrer">
          View original announcement ↗
        </a>
      )}
    </section>
  );
}
