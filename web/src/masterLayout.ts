// Shared browser layout for master-style documents. Parse the resume into sections and measure
// lines before rendering pages.
// The browser edition runs offline. Use the same Carlito metrics and style sheet as server/master.py.
import fontkit from "@pdf-lib/fontkit";
import { zipSync, strToU8 } from "fflate";
import theme from "../../server/resume_style.json";
import regular from "../../server/fonts/Carlito-Regular.ttf?url";
import bold from "../../server/fonts/Carlito-Bold.ttf?url";
import italic from "../../server/fonts/Carlito-Italic.ttf?url";
import type { Data } from "./api";

type Kind = keyof typeof theme.styles;
type Run = { kind: Kind; text: string; width: number };
type Block = {
  kind: Kind;
  rows: Run[][];
  step: number;
  before: number;
  height: number;
};
export type Mark = {
  text: string;
  face: string;
  size: number;
  color: string;
  x: number;
  y: number;
  rule?: boolean;
};
type Input = [Kind, string, string?];
const centered = new Set(["contact", "target", "name", "footer"]);
const jobs = ["PROFESSIONAL EXPERIENCE", "RELEVANT EMPLOYMENT"];
const skills = Object.entries(theme.skills).map(
  ([key, re]) => [key, new RegExp(re, "i")] as const,
);
const style = (kind: Kind) =>
  theme.styles[kind] as [string, number, string, number, number];
const urls = { Regular: regular, Bold: bold, Italic: italic };
async function load() {
  return Object.fromEntries(
    await Promise.all(
      Object.entries(urls).map(async ([face, url]) => {
        const response = await fetch(url);
        if (!response.ok) throw Error("Cannot load local resume fonts.");
        const bytes = new Uint8Array(await response.arrayBuffer());
        return [face, { bytes, font: fontkit.create(bytes) }] as const;
      }),
    ),
  );
}
let cached: ReturnType<typeof load> | undefined;

function parse(text: string) {
  const lines = text
    .trim()
    .split(/\r?\n/)
    .map((x) => x.trim());
  if (!lines[0]) throw Error("Draft cannot be empty.");
  const items: Input[] = [["name", lines[0]]];
  let section = "",
    first = true,
    contact = true;
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i];
    if (!line) {
      contact = false;
      first = true;
      continue;
    }
    if (Object.hasOwn(theme.headings, line)) {
      section = theme.headings[line as keyof typeof theme.headings];
      items.push(["heading", section]);
      first = true;
      continue;
    }
    if (line === "TARGET POSITION" || line === "TARGET ANNOUNCEMENT") {
      section = "target";
      continue;
    }
    if (/^[-•*]\s+/.test(line))
      items.push(["bullet", "• " + line.slice(1).trim()]);
    else if (
      !section &&
      contact &&
      i <= 3 &&
      /[@|\d]|linkedin|https?:\/\//.test(line)
    )
      items.push(["contact", line]);
    else if (section === "target") items.push(["target", line]);
    else if (section === "TECHNICAL SKILLS") {
      if (line.includes(":"))
        items.push([
          "skill",
          line.slice(0, line.indexOf(":") + 1),
          line.slice(line.indexOf(":") + 1),
        ]);
      else {
        const groups = new Map<string, string[]>();
        for (const v of line
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean)) {
          const group =
            skills.find(([, re]) => re.test(v))?.[0] || "Additional skills";
          if (!groups.has(group)) groups.set(group, []);
          groups.get(group)!.push(v);
        }
        for (const [group, values] of groups)
          items.push(["skill", group + ":", values.join(", ")]);
      }
    } else if (
      [...jobs, "EDUCATION"].includes(section) &&
      /\b(?:19|20)\d\d\b/.test(line) &&
      !line.includes("|")
    )
      items.push(["date", line]);
    else if (section === "NOTABLE PROJECTS" && /^skills used:/i.test(line))
      items.push(["note", line]);
    else if (
      ([...jobs, "EDUCATION", "CERTIFICATION(S)"].includes(section) &&
        /^[^:|]+\|/.test(line)) ||
      (section === "NOTABLE PROJECTS" && first && line.length < 100)
    ) {
      const n = line.indexOf("|");
      items.push(
        n < 0
          ? ["title", line]
          : ["title", line.slice(0, n).trim(), "| " + line.slice(n + 1).trim()],
      );
    } else if (
      jobs.includes(section) &&
      /^[-•*]\s+/.test(lines[i + 1] || "") &&
      line.length < 100
    )
      items.push(["title", line]);
    else items.push(["body", line]);
    first = false;
  }
  return items;
}

// Calculate positions from the style settings and available page width. The preview consumes
// these page objects.
export async function masterLayout(d: Data) {
  const fonts = await (cached ??= load().catch((e) => {
    cached = undefined;
    throw e;
  }));
  const items = parse(d.text);
  const width = (text: string, k: Kind) => {
    const [face, size] = style(k),
      font = fonts[face].font;
    let n = 0;
    for (const char of text)
      n += font.glyphForCodePoint(char.codePointAt(0)!).advanceWidth;
    return (n * size) / font.unitsPerEm;
  };
  function wrap([kind, head, tail]: Input, compact: number): Block {
    const [, , , leading, gap] = style(kind),
      step = leading === 12 ? leading - compact : leading,
      before = Math.max(0, gap - compact);
    const room = kind === "bullet" ? 504 : 516;
    const rows: Run[][] = [];
    let row: Run[] = [],
      used = 0;
    for (const [value, k] of [
      [head, kind],
      [tail || "", "body"],
    ] as const) {
      for (const word of value.split(/\s+/).filter(Boolean)) {
        const size = width(word, k);
        if (size > room)
          throw Error("Split very long words or links before export.");
        if (row.length && used + width(" ", k) + size > room) {
          rows.push(row);
          row = [];
          used = 0;
        }
        const part = (row.length ? " " : "") + word,
          w = width(part, k);
        used += w;
        const last = row.at(-1);
        if (last?.kind === k) {
          last.text += part;
          last.width += w;
        } else row.push({ kind: k, text: part, width: w });
      }
    }
    if (row.length) rows.push(row);
    return {
      kind,
      rows,
      step,
      before,
      height: before + step * rows.length + (kind === "heading" ? 4 : 0),
    };
  }
  // Decide where content must move to the next page while keeping related lines together.
  function paginate(compact: number) {
    const blocks = items.map((x) => wrap(x, compact)),
      pages: Block[][] = [[]];
    let used = 0,
      section = "";
    for (const [i, b] of blocks.entries()) {
      if (b.kind === "heading") section = b.rows[0][0].text;
      let required = b.height;
      if (["heading", "title", "date"].includes(b.kind)) {
        for (const next of blocks.slice(i + 1, i + 5)) {
          if (next.kind === "heading") break;
          required += next.height;
          if (!["title", "date"].includes(next.kind)) break;
        }
      }
      if (
        !compact &&
        b.kind === "title" &&
        i &&
        blocks[i - 1].kind !== "heading"
      ) {
        let entry = b.height;
        for (const next of blocks.slice(i + 1, i + 18)) {
          if (["heading", "title"].includes(next.kind)) break;
          entry += next.height;
        }
        if (entry <= 180) required = entry;
      }
      if (used && used + required > 710) {
        pages.push([]);
        used = 0;
        if (b.kind !== "heading" && jobs.includes(section)) {
          const header = wrap(["heading", section + " (CONTINUED)"], compact);
          pages.at(-1)!.push(header);
          used = header.height;
        }
      }
      if (used + b.height > 710)
        throw Error("Break a very long paragraph into shorter lines.");
      pages.at(-1)!.push(b);
      used += b.height;
    }
    return pages;
  }
  const limit = Math.min(d.pages, d.kind === "Federal resume" ? 2 : 5);
  let pages = paginate(0);
  for (const compact of [0.5, 1])
    if (pages.length > limit) pages = paginate(compact);
  const name = items[0][1].split(/\s+/),
    role = items.find((x) => x[0] === "target")?.[1].split(" at ")[0];
  let footer = [name.length > 1 ? name[0] + " " + name.at(-1) : name[0], role]
    .filter(Boolean)
    .join("  |  ");
  if (width(footer, "footer") > 465) footer = name.join(" ").slice(0, 60);
  const marks = pages.map((page, i) => {
    let y = 33;
    const output: Mark[] = [];
    for (const b of [
      ...page,
      wrap(["footer", footer + "  ||  " + (i + 1)], 0),
    ]) {
      y = (b.kind === "footer" ? 762 : y) + b.before;
      for (const [n, row] of b.rows.entries()) {
        y += b.step;
        let x = centered.has(b.kind)
          ? (612 - row.reduce((w, v) => w + v.width, 0)) / 2
          : 45;
        if (n && b.kind === "bullet") x += width("• ", "bullet");
        for (const run of row) {
          const [face, size, color] = style(run.kind);
          output.push({ text: run.text, x, y: y - 2, face, size, color });
          x += run.width;
        }
      }
      if (b.kind === "heading") {
        output.at(-1)!.rule = true;
        y += 4;
      }
    }
    return output;
  });
  return { fonts, pages, marks, footer, limit };
}

const escape = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
function word(pages: Block[][], footer: string) {
  const w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships";
  const run = (kind: Kind, text: string) => {
    const [face, size, color] = style(kind);
    return `<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>${face === "Bold" ? "<w:b/>" : face === "Italic" ? "<w:i/>" : ""}<w:color w:val="${color}"/><w:sz w:val="${2 * size}"/></w:rPr><w:t xml:space="preserve">${escape(text)}</w:t></w:r>`;
  };
  const body = pages
    .map((page, n) =>
      page
        .map((b, i) => {
          const h = b.kind === "heading";
          return `<w:p><w:pPr>${n && !i ? "<w:pageBreakBefore/>" : ""}${h ? '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="1F4E79"/></w:pBdr>' : ""}<w:spacing w:before="${b.before * 20}" w:after="${h ? 80 : 0}" w:lineRule="exact" w:line="${b.step * 20}"/>${b.kind === "bullet" ? '<w:ind w:left="140" w:hanging="140"/>' : ""}${centered.has(b.kind) ? '<w:jc w:val="center"/>' : ""}</w:pPr>${b.rows.map((row) => row.map((r) => run(r.kind, r.text)).join("")).join("<w:r><w:br/></w:r>")}</w:p>`;
        })
        .join(""),
    )
    .join("");
  const bytes = zipSync({
    "[Content_Types].xml": strToU8(
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>',
    ),
    "_rels/.rels": strToU8(
      `<Relationships xmlns="${pkg}"><Relationship Id="r1" Type="${rel}/officeDocument" Target="word/document.xml"/></Relationships>`,
    ),
    "word/_rels/document.xml.rels": strToU8(
      `<Relationships xmlns="${pkg}"><Relationship Id="r2" Type="${rel}/footer" Target="footer1.xml"/></Relationships>`,
    ),
    "word/footer1.xml": strToU8(
      `<w:ftr xmlns:w="${w}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>${run("footer", footer + "  ||  ")}<w:fldSimple w:instr="PAGE">${run("footer", "1")}</w:fldSimple></w:p></w:ftr>`,
    ),
    "word/document.xml": strToU8(
      `<w:document xmlns:w="${w}" xmlns:r="${rel}"><w:body>${body}<w:sectPr><w:footerReference w:type="default" r:id="r2"/><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="660" w:bottom="760" w:left="900" w:right="900" w:footer="320"/></w:sectPr></w:body></w:document>`,
    ),
  });
  return new Blob([new Uint8Array(bytes)], {
    type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  });
}

// Translate the laid-out resume into the requested downloadable format.
export async function masterFile(d: Data, fmt: string) {
  const { fonts, pages, marks, footer, limit } = await masterLayout(d);
  if (pages.length > limit)
    throw Error(
      "Draft needs " +
        pages.length +
        " pages. Shorten it to fit the " +
        limit +
        "-page limit.",
    );
  if (fmt === "txt") return new Blob([d.text]);
  if (fmt === "docx") return word(pages, footer);
  const { PDFDocument, rgb } = await import("pdf-lib");
  const doc = await PDFDocument.create();
  doc.registerFontkit(fontkit);
  const embedded = Object.fromEntries(
    await Promise.all(
      Object.entries(fonts).map(
        async ([k, f]) =>
          [
            k,
            await doc.embedFont(f.bytes, {
              // Subsetting Carlito in fontkit drops visible glyphs despite valid text extraction.
              subset: false,
              features: { liga: false, clig: false },
            }),
          ] as const,
      ),
    ),
  );
  for (const rows of marks) {
    const page = doc.addPage([612, 792]);
    for (const { text, x, y, face, size, color, rule } of rows) {
      const channel = (i: number) => parseInt(color.slice(i, i + 2), 16) / 255;
      const ink = rgb(channel(0), channel(2), channel(4));
      page.drawText(text, {
        x,
        y: 792 - y,
        font: embedded[face],
        size,
        color: ink,
      });
      if (rule)
        page.drawLine({
          start: { x: 45, y: 792 - y - 3.5 },
          end: { x: 567, y: 792 - y - 3.5 },
          thickness: 0.8,
          color: ink,
        });
    }
  }
  return new Blob([new Uint8Array(await doc.save())], {
    type: "application/pdf",
  });
}
