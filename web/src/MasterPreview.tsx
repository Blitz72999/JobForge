// Display the pages calculated by masterLayout so the preview follows the same line wrapping
// and page breaks as the document layout.
import { useState, useEffect } from "react";
import type { Mark } from "./masterLayout";

export function MasterPreview({
  text,
  kind,
  pages,
}: {
  text: string;
  kind: string;
  pages: number;
}) {
  const [open, setOpen] = useState(false);
  const [marks, setMarks] = useState<Mark[][]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    let active = true;
    const timer = setTimeout(() => {
      import("./masterLayout")
        .then((m) => m.masterLayout({ text, kind, pages }))
        .then((layout) => {
          if (active) {
            setMarks(layout.marks);
            setError(
              layout.pages.length > layout.limit
                ? "This draft exceeds your page limit. Shorten the text before exporting."
                : "",
            );
          }
        })
        .catch((e) => {
          if (active) {
            setMarks([]);
            setError(e.message);
          }
        });
    }, 150);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [open, text, kind, pages]);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Preview formatted resume</summary>
      {error && <p className="warn">{error}</p>}
      {!marks.length && !error && open && <p>Preparing preview…</p>}
      {open &&
        marks.map((rows, n) => (
          <div key={n} className="master-page">
            <small>
              Page {n + 1} of {marks.length}
            </small>
            <svg
              viewBox="0 0 612 792"
              aria-label={"Resume page " + (n + 1)}
              role="img"
            >
              {rows.map(({ text, x, y, size, color, face, rule }, i) => (
                <g key={i}>
                  <text
                    x={x}
                    y={y}
                    fill={"#" + color}
                    style={{
                      fontFamily: "Carlito, Calibri, sans-serif",
                      fontSize: size,
                      fontWeight: face === "Bold" ? 700 : 400,
                      fontStyle: face === "Italic" ? "italic" : "normal",
                      whiteSpace: "pre",
                      letterSpacing: 0,
                    }}
                  >
                    {text}
                  </text>
                  {rule && (
                    <line
                      x1="45"
                      x2="567"
                      y1={y + 3.5}
                      y2={y + 3.5}
                      stroke={"#" + color}
                      strokeWidth=".8"
                    />
                  )}
                </g>
              ))}
            </svg>
          </div>
        ))}
    </details>
  );
}
