// Browser-only file handling. Read a user-selected resume or create a download locally when the
// Windows export endpoint is unavailable.
import { unzipSync, strFromU8, zipSync, strToU8 } from "fflate";
import { detect, items } from "./localMatch";
import type { Data } from "./api";
export function download(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
// Choose a reader for the upload format and return text the profile form can use.
export async function readResume(file: File) {
  if (!file.size || file.size > 5000000)
    throw Error("Upload a nonempty file of up to 5 MB.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  if (/\.txt$/i.test(file.name))
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  else if (/\.docx$/i.test(file.name)) {
    const name = "word/document.xml";
    const xml = unzipSync(bytes, {
      filter: (f) => f.name === name && f.originalSize < 12000000,
    })[name];
    if (!xml || xml.length > 12000000)
      throw Error("Invalid or oversized DOCX.");
    const doc = new DOMParser().parseFromString(
      strFromU8(xml),
      "application/xml",
    );
    text = Array.from(
      doc.getElementsByTagNameNS("*", "p"),
      (x) => x.textContent,
    ).join("\n");
  } else if (/\.pdf$/i.test(file.name)) {
    const pdf = await import("pdfjs-dist");
    pdf.GlobalWorkerOptions.workerSrc = (
      await import("pdfjs-dist/build/pdf.worker.min.mjs?url")
    ).default;
    const task = pdf.getDocument({
      data: bytes,
      useWorkerFetch: false,
      isEvalSupported: false,
    } as any);
    const doc = await task.promise;
    try {
      if (doc.numPages > 30) throw Error("Use a PDF with at most 30 pages.");
      for (let i = 1; i <= doc.numPages; i++) {
        const page = await doc.getPage(i);
        for (const item of (await page.getTextContent()).items)
          if ("str" in item) text += item.str + (item.hasEOL ? "\n" : " ");
        text += "\n";
      }
    } finally {
      await task.destroy();
    }
  } else throw Error("Upload a PDF, DOCX or UTF-8 TXT file.");
  if (!text.trim() || text.length > 50000 || text.includes("\0"))
    throw Error(
      "Use a text-based resume with up to 50,000 characters. Scans need OCR first.",
    );
  const lines = text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (/\.pdf$/i.test(file.name))
    for (let i = lines.length - 1; i >= 0 && lines.length > 1; i--)
      if (/\|\s*\|\s*\d+$/.test(lines[i])) lines.splice(i, 1);
  const out: Data = { name: lines.shift()!.slice(0, 140) };
  const keys: Record<string, string> = {
    summary: "summary",
    "professional summary": "summary",
    "technical skills": "skills",
    skills: "skills",
    "core competencies": "skills",
    experience: "experience",
    "professional experience": "experience",
    "work experience": "experience",
    "work history": "experience",
    "employment history": "experience",
    education: "education",
    projects: "projects",
    "notable projects": "projects",
    "certification(s)": "certifications",
    "professional experience (continued)": "experience",
    certifications: "certifications",
    "security clearance": "clearance",
  };
  let section = "summary",
    categorized = false;
  for (let line of lines) {
    const head = line.split(":")[0].trim().toLowerCase();
    if (Object.hasOwn(keys, head)) {
      section = keys[head];
      line = line.split(":").slice(1).join(":").trim();
    }
    const label = section === "skills" && /^[\w &/()-]{2,55}:/.test(line);
    if (label) {
      categorized = true;
      line = line.replace(/^[\w &/()-]{2,55}:\s*/, "");
    }
    if (
      section === "summary" &&
      line.includes("@") &&
      line.includes("|") &&
      /^[^|]+, [A-Z]{2}(?: \d{5})?$/.test(line.split("|")[0].trim())
    ) {
      out.location = line.split("|")[0].trim();
      line = line.slice(line.indexOf("|") + 1).trim();
    }
    if (section === "summary")
      for (const [k, re] of Object.entries({
        email: /[\w.+-]+@[\w.-]+\.\w+/,
        phone: /(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}/,
        links: /(?:https?:\/\/|(?:www\.)?linkedin\.com\/)\S+/,
      })) {
        const found = line.match(re)?.[0];
        if (found) {
          out[k] = found;
          line = line.replace(found, "").replace(/^[|, ]+|[|, ]+$/g, "");
        }
      }
    if (line) {
      const previous = out[section] || "",
        last = previous.split("\n").at(-1) || "";
      const wrap =
        (/\.pdf$/i.test(file.name) &&
          ["experience", "projects"].includes(section) &&
          /^[•-] /.test(last) &&
          !/[.!?]$/.test(last) &&
          !/[|•]/.test(line) &&
          !line.startsWith("- ")) ||
        (section === "skills" &&
          (previous.endsWith(",") ||
            (/\.pdf$/i.test(file.name) && categorized && !label)));
      out[section] = [previous, line].filter(Boolean).join(wrap ? " " : "\n");
    }
  }
  out.skills = Array.from(
    new Set([...items(out.skills), ...detect(text)]),
  ).join(", ");
  return out;
}
const escapeXML = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
// Dispatch by output format and layout before starting the download.
export async function exportDraft(d: Data, fmt: string, id: number) {
  if (d.template === "Master" && d.kind !== "Cover letter") {
    const { masterFile } = await import("./masterLayout");
    return download(await masterFile(d, fmt), d.kind + "-" + id + "." + fmt);
  }
  const { PDFDocument, StandardFonts, rgb } = await import("pdf-lib");
  const doc = await PDFDocument.create(),
    font = await doc.embedFont(StandardFonts.Helvetica);
  const rows: { line: string; size: number; start: boolean; title: boolean }[] =
    [];
  let height = 0,
    pages = 1;
  const width = (x: string, size: number) =>
    font.widthOfTextAtSize(x.replace(/[^\x20-\xff•–—’“”‘]/g, "?"), size);
  for (const [i, line] of (d.text as string).split("\n").entries()) {
    const title = i === 0 || (/^[A-Z ]+$/.test(line) && line.length < 45);
    const size = i === 0 ? 16 : title ? 11 : 10;
    let part = "";
    function push() {
      const step = part ? size + 4 : 8,
        start = height + step > 665;
      if (start) {
        pages++;
        height = 0;
      }
      rows.push({ line: part, size, start, title });
      height += step;
      part = "";
    }
    for (const word of line.split(/\s+/)) {
      if (width(word, size) > 490)
        throw Error("Shorten long words or links before exporting.");
      if (width(part + " " + word, size) > 490) push();
      part = part ? part + " " + word : word;
    }
    push();
  }
  if (pages > Math.min(d.pages, d.kind === "Federal resume" ? 2 : 5))
    throw Error(
      "Draft needs " + pages + " pages. Shorten it before exporting.",
    );
  const filename = d.kind + "-" + id + "." + fmt;
  if (fmt === "txt") return download(new Blob([d.text]), filename);
  if (fmt === "pdf") {
    let page = doc.addPage([612, 792]),
      y = 750;
    for (const row of rows) {
      if (row.start) {
        page = doc.addPage([612, 792]);
        y = 750;
      }
      y -= row.line ? row.size + 4 : 8;
      try {
        page.drawText(row.line, {
          font,
          x: 48,
          y,
          size: row.size,
          color:
            row.title && d.template === "Modern"
              ? rgb(0.07, 0.31, 0.4)
              : rgb(0.07, 0.07, 0.07),
        });
      } catch {
        throw Error(
          "This PDF font cannot represent a character. Use DOCX to preserve the original text.",
        );
      }
    }
    return download(
      new Blob([new Uint8Array(await doc.save())], { type: "application/pdf" }),
      filename,
    );
  }
  const content = rows
    .map(
      (r) =>
        "<w:p><w:pPr>" +
        (r.start ? "<w:pageBreakBefore/>" : "") +
        '<w:spacing w:before="0" w:after="0" w:lineRule="exact" w:line="' +
        (r.line ? r.size + 4 : 8) * 20 +
        '"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Arial"/><w:sz w:val="' +
        r.size * 2 +
        '"/>' +
        (r.title
          ? '<w:b/><w:color w:val="' +
            (d.template === "Modern" ? "124D62" : "121212") +
            '"/>'
          : "") +
        "</w:rPr><w:t>" +
        escapeXML(r.line) +
        "</w:t></w:r></w:p>",
    )
    .join("");
  const bytes = zipSync({
    "[Content_Types].xml": strToU8(
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
    ),
    "_rels/.rels": strToU8(
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
    ),
    "word/document.xml": strToU8(
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' +
        content +
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="840" w:bottom="840" w:left="840" w:right="840"/></w:sectPr></w:body></w:document>',
    ),
  });
  download(new Blob([new Uint8Array(bytes)]), filename);
}
