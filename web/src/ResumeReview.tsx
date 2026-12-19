// Import previews are temporary. Only the fields the user explicitly chooses
// move to the editor, and verification is still required before saving them.
import { useState } from "react";
import { RotateCw } from "lucide-react";
import { hosted, request, type Data, type Run } from "./api";

const sections = {
  summary: "Summary",
  experience: "Employment",
  education: "Education",
  skills: "Skills",
  projects: "Projects",
  certifications: "Certifications",
  clearance: "Clearance",
};

export function ResumeReview({
  draft,
  unassigned,
  run,
  apply,
}: {
  draft: Data;
  unassigned: string;
  run: Run;
  apply: (patch: Data, other: string) => void;
}) {
  const [preview, setPreview] = useState<Data>();
  const [selected, choose] = useState<string[]>([]);
  const other = preview ? preview.unassigned : unassigned;
  // An empty summary can be intentional when the original only contains
  // work and education. Clearing it always requires a separate opt-in.
  const changes = Object.entries(sections).filter(
    ([key]) =>
      preview &&
      (preview[key] || key === "summary") &&
      (preview[key] || "") !== (draft[key] || ""),
  );
  if (!draft.original) return null;
  return (
    <>
      {!preview ? (
        <button
          className="link"
          onClick={() =>
            run(
              async () => {
                const parsed = await request("reparse/" + draft.original, {});
                choose([]);
                setPreview(parsed);
              },
              "",
              false,
            )
          }
        >
          <RotateCw size={15} /> Re-read original resume
        </button>
      ) : (
        <section className="inset">
          <h3>Review section changes</h3>
          <p>
            {changes.length
              ? "Select the sections to replace in this draft. Expand each section to compare the wording."
              : "The detected sections match your draft."}{" "}
            Your saved versions stay unchanged.
          </p>
          {changes.map(([key, label]) => (
            <div key={key}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={selected.includes(key)}
                  onChange={(e) =>
                    choose(
                      e.target.checked
                        ? [...selected, key]
                        : selected.filter((k) => k !== key),
                    )
                  }
                />
                {preview[key]
                  ? "Replace " + label
                  : "Clear " + label + " (no text found)"}
              </label>
              <details>
                <summary>Compare {label.toLowerCase()}</summary>
                <label>
                  In this draft
                  <textarea readOnly rows={4} value={draft[key] || ""} />
                </label>
                <label>
                  From the original
                  <textarea readOnly rows={4} value={preview[key] || ""} />
                </label>
              </details>
            </div>
          ))}
          {!hosted &&
            (selected.includes("experience") ||
              selected.includes("education")) && (
              <p>
                Firefox autofill entries stay unchanged. Use “Rebuild from
                resume text” below to update them after review.
              </p>
            )}
          {changes.length > 0 && (
            <button
              className="btn primary"
              disabled={!selected.length}
              onClick={() => {
                apply(
                  Object.fromEntries(
                    selected.map((k) => [k, preview[k] || ""]),
                  ),
                  preview.unassigned || "",
                );
                setPreview(undefined);
              }}
            >
              Apply selected sections ({selected.length})
            </button>
          )}
          <button className="btn" onClick={() => setPreview(undefined)}>
            Close comparison
          </button>
        </section>
      )}
      {other && (
        <section className="inset">
          <h3>Text to review</h3>
          <p>
            These lines had no clear destination. Copy any details you want to
            keep into the fields below. The original file keeps all the text.
          </p>
          <textarea
            aria-label="Unassigned resume text"
            rows={5}
            readOnly
            value={other}
          />
        </section>
      )}
    </>
  );
}
