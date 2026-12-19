// Check the editable text, not just the saved version. An optional Ollama
// alternative stays in preview until accepted. Saving remains a separate action.
import { useState } from "react";
import { request, type Data, type Run, type Job } from "./api";

export function DraftReview({
  text,
  job,
  update,
  options,
  run,
  canRewrite,
  letter,
}: {
  text: string;
  job: Job;
  update: (x: string) => void;
  options: Data;
  run: Run;
  canRewrite: boolean;
  letter: boolean;
}) {
  const [choice, select] = useState(1);
  const [alternative, show] = useState<Data>();
  const blocks = text.split(/\n[ \t]*\n/);
  const index = blocks.length - 4 + choice;
  const body = letter ? blocks.slice(-4, -1).join(" ") : text;
  const valid =
    blocks.length >= 6 &&
    /^(Dear |Hello )/i.test(blocks.at(-5) || "") &&
    /^(Sincerely,|Best,)/i.test(blocks.at(-1) || "");
  const phrases = body
    .split(/(?:[.!?]\s+|\n+)/)
    .map((line) =>
      line
        .replace(/^[•* -]+/, "")
        .trim()
        .toLowerCase(),
    )
    .filter((s) => s.split(/\s+/).length >= 5);
  const starts = phrases.map((line) => line.split(/\s+/).slice(0, 3).join(" "));
  const repeated = [
    ...new Set(starts.filter((s, i) => starts.indexOf(s) !== i)),
  ];
  const skills = [...new Set<string>(job.report?.transferable || [])];
  const words = body.trim().split(/\s+/).filter(Boolean).length;
  const omitted = skills.filter(
    (s) => !body.toLowerCase().includes(s.toLowerCase()),
  );
  const draft =
    alternative?.source === text &&
    alternative?.index === choice &&
    alternative?.tone === options.tone
      ? alternative
      : null;
  return (
    <details className="inset">
      <summary>
        Writing review{canRewrite ? " and paragraph alternatives" : ""}
      </summary>
      <p>
        {words.toLocaleString()} words{letter ? " in body" : ""}
        {skills.length > 0
          ? " · " +
            (skills.length - omitted.length) +
            " of " +
            skills.length +
            " matched skill names appear verbatim"
          : ""}
      </p>
      {!!omitted.length && (
        <p>
          Check relevance before adding any of these terms ·{" "}
          {omitted.join(", ")}
        </p>
      )}
      {!!repeated.length && (
        <p className="warn">Repeated openings · {repeated.join(" / ")}</p>
      )}
      {letter && words > 230 && (
        <p className="warn">
          Consider shortening the letter to keep the emphasis on your strongest
          example.
        </p>
      )}
      <small>
        These are editing prompts. They cannot predict an employer’s screening
        result.
      </small>
      {canRewrite &&
        (valid ? (
          <>
            <div className="toolbar">
              <label>
                Paragraph
                <select
                  value={choice}
                  onChange={(e) => {
                    select(+e.target.value);
                    show(undefined);
                  }}
                >
                  <option value={0}>Opening</option>
                  <option value={1}>Accomplishments</option>
                  <option value={2}>Closing</option>
                </select>
              </label>
              <button
                className="btn"
                onClick={() =>
                  run(
                    async () => {
                      const result = await request(
                        "jobs/" + job.id + "/paragraph",
                        {
                          ...options,
                          kind: "Cover letter",
                          index: choice,
                          previous: blocks[index],
                        },
                      );
                      show({
                        ...result,
                        source: text,
                        index: choice,
                        tone: options.tone,
                      });
                    },
                    "",
                    false,
                  )
                }
              >
                Suggest with Ollama
              </button>
            </div>
            {draft && (
              <div className="inset">
                <strong>Suggested paragraph</strong>
                <p>{draft.text}</p>
                <small>Check the wording against the verified evidence</small>
                {draft.evidence.map((line: string, i: number) => (
                  <p key={i}>{line}</p>
                ))}
                <button
                  className="btn primary"
                  onClick={() => {
                    const separators = text.split(/(\n[ \t]*\n)/);
                    separators[index * 2] = draft.text;
                    update(separators.join(""));
                    show(undefined);
                  }}
                >
                  Use in editor
                </button>{" "}
                <button className="btn" onClick={() => show(undefined)}>
                  Discard
                </button>
              </div>
            )}
            <p>
              Only the chosen paragraph will change. Check it with the other
              paragraphs, then save the draft.
            </p>
          </>
        ) : (
          <p>
            Keep the greeting, three paragraphs and signature separated by blank
            lines to suggest one paragraph.
          </p>
        ))}
    </details>
  );
}
