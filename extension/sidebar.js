// Keep the assistant open alongside a multi-step application. Track which page owns the current
// scan and selected job.
const $ = (id) => document.getElementById(id);
const statusMsg = (t) => ($("status").textContent = t);
function node(parent, tag, text = "", cls = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  parent.append(el);
  return el;
}
const action = (fn) => async (e) => {
  const button = e.currentTarget;
  button.disabled = true;
  try {
    await fn();
  } catch (error) {
    statusMsg(error.message);
  } finally {
    button.disabled = false;
  }
};
function button(parent, text, fn, cls) {
  const b = node(parent, "button", text, cls);
  b.onclick = action(fn);
  return b;
}
function select(parent, items) {
  const el = node(parent, "select");
  for (const [id, text] of items) el.add(new Option(text, id));
  return el;
}
const active = async () =>
  (await browser.tabs.query({ active: true, currentWindow: true }))[0];
const send = (tab, type, data = {}) =>
  browser.tabs.sendMessage(tab, { type, ...data });
let context = "",
  site = "",
  jobs = [],
  bound = "",
  generation = 0,
  watching = false;
function reset() {
  generation++;
  $("list").replaceChildren();
  $("progress").replaceChildren();
  statusMsg("");
}
function clearJob() {
  reset();
  $("job").value = "";
  $("docs").replaceChildren();
  bound = "";
}
// Watch for page changes that can invalidate the previous field inventory.
async function watch() {
  if (watching || document.hidden) return;
  watching = true;
  try {
    const tab = await active();
    let info;
    try {
      info = await send(tab.id, "page");
    } catch {
      await browser.tabs.executeScript(tab.id, { file: "content.js" });
      info = await send(tab.id, "page");
    }
    if (!info?.instance) throw Error();
    const key = [tab.id, info.instance, info.step].join("|");
    const binding = tab.id + "|" + info.origin;
    if (context !== key) {
      const previous = !!context;
      context = key;
      if (bound !== binding) clearJob();
      else reset();
      site = info.origin;
      $("host").textContent = site;
      $("page").textContent =
        info.source +
        " · " +
        (info.application ? "Application detected · " : "") +
        info.step;
      if (previous && bound && info.application)
        statusMsg("New step detected. Review fields again.");
    }
  } catch {
    if (context) clearJob();
    site = context = "";
    $("host").textContent = "";
    $("page").textContent =
      "Click the JobForge toolbar icon on the application tab to grant access.";
  } finally {
    watching = false;
  }
}
$("permit").onclick = action(async () => {
  if (!site.startsWith("https://"))
    throw Error("Open an HTTPS application via the toolbar first.");
  const ok = await browser.permissions.request({ origins: [site + "/*"] });
  statusMsg(
    ok ? "Page detection enabled on this site." : "Site permission declined.",
  );
});
$("forget").onclick = action(async () => {
  if (!site.startsWith("https://"))
    throw Error("Select the previously allowed site.");
  await browser.permissions.remove({ origins: [site + "/*"] });
  clearJob();
  statusMsg("Site permission removed. Close this tab to end temporary access.");
});
$("connect").onclick = action(async () => {
  jobs = await api("jobs");
  clearJob();
  $("filter").value = "";
  showJobs();
  statusMsg(
    !jobs.length
      ? "No jobs saved. Import the posting using the toolbar first."
      : !context
        ? "Click the toolbar icon on the employer tab to grant page access."
        : "Select the application that matches this tab.",
  );
  $("connect").textContent = "Refresh jobs and documents";
});
// Filter the saved applications locally. Changing the search must also
// discard old field choices so a previous job cannot fill a new form.
function showJobs() {
  const words = $("filter").value.toLowerCase().trim().split(/\s+/);
  const results = jobs.filter((j) =>
    words.every((word) =>
      (j.title + " " + j.company + " #" + j.id).toLowerCase().includes(word),
    ),
  );
  $("job").replaceChildren(
    new Option(
      results.length
        ? "Choose a job (" + results.length + ")"
        : "No matching jobs",
      "",
    ),
  );
  for (const j of results)
    $("job").add(
      new Option(j.title + " · " + j.company + " (#" + j.id + ")", j.id),
    );
}
$("filter").oninput = () => {
  clearJob();
  showJobs();
};
$("job").onchange = async () => {
  reset();
  $("docs").replaceChildren();
  const j = jobs.find((j) => j.id === +$("job").value);
  if (!j || !context) {
    clearJob();
    if (j)
      statusMsg(
        "Click the toolbar icon on the application tab first, then select this job again.",
      );
    return;
  }
  bound = context.split("|")[0] + "|" + site;
  const docs = $("docs");
  if (!j.documents.length)
    node(docs, "small", "Approve documents in JobForge, then refresh.");
  else {
    const details = node(docs, "details");
    node(details, "summary", "Prepare approved attachments");
    const kind = select(
      details,
      j.documents.map((k) => [k, k]),
    );
    const fmt = select(details, [
      ["pdf", "PDF"],
      ["docx", "Word"],
    ]);
    button(details, "Download for manual upload", async () => {
      const name = kind.value,
        ext = fmt.value;
      const blob = await api(
        "document/" +
          j.id +
          "?kind=" +
          encodeURIComponent(name) +
          "&fmt=" +
          ext,
        null,
        true,
      );
      const a = node(details, "a");
      a.href = URL.createObjectURL(blob);
      a.download = name.replaceAll(" ", "-") + "-" + j.id + "." + ext;
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    });
  }
  button(docs, "Open package in JobForge", () =>
    browser.tabs.create({ url: "http://localhost:3000/#job/" + j.id }),
  );
};
function fits(f, t) {
  return (
    !!t.trim() &&
    (!f.characters || t.length <= f.characters) &&
    (!f.words || t.trim().split(/\s+/).length <= f.words)
  );
}
// Build the review controls from the current scan so users can choose which values to transfer.
async function review() {
  await watch();
  const tab = await active(),
    job = +$("job").value;
  if (!job || !site || bound !== tab.id + "|" + site)
    throw Error("Connect and select the matching saved job first.");
  reset();
  const version = generation;
  const p = await api("profile?job=" + job);
  p.answers.sort((a, b) => Number(b.job === job) - Number(a.job === job));
  const page = await send(tab.id, "review");
  if (generation !== version || site !== page.origin) return;
  const root = $("list"),
    missing = page.fields.filter((f) => f.missing),
    fields = page.fields;
  const progress = $("progress");
  const key = "steps-" + job,
    stored = (await browser.storage.local.get(key))[key] || [];
  if (version !== generation) return;
  const fingerprint = [
    page.source,
    page.step,
    ...fields.map((f) => f.question),
  ].join("|");
  const hash = Array.from(
    new Uint8Array(
      await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(fingerprint),
      ),
    ),
  )
    .slice(0, 10)
    .join("-");
  const steps = [...new Set([...stored, hash])];
  await browser.storage.local.set({ [key]: steps });
  if (version !== generation) return;
  node(
    progress,
    "strong",
    steps.length +
      " distinct steps reviewed · " +
      missing.length +
      " required fields empty",
  );
  if (missing.length)
    node(
      progress,
      "p",
      [
        ...new Set(
          missing.map((f) =>
            f.sensitive ? "Sensitive field" : f.label || "Unlabeled field",
          ),
        ),
      ].join(" · "),
      "warn",
    );
  if (fields.some((f) => f.type === "file"))
    node(
      progress,
      "p",
      "File upload detected. Choose an approved document above and attach it manually.",
    );
  const choices = [],
    questions = [],
    groups = new Map();
  for (const f of fields) {
    if (f.sensitive || f.type === "file" || f.checked) continue;
    if (f.history && p.fields[f.history]?.length && !f.value) {
      const id = f.history + f.row;
      if (!groups.has(id)) {
        const label = node(
          root,
          "label",
          (f.history === "roles" ? "Employment" : "Education") +
            " entry " +
            (f.row + 1),
        );
        const chooser = select(label, [
          ["-1", "Skip entry"],
          ...p.fields[f.history].map((r, i) => [
            i,
            [r.title, r.employer, r.school, r.degree, r.start]
              .filter(Boolean)
              .join(" · "),
          ]),
        ]);
        chooser.value =
          f.row < p.fields[f.history].length ? String(f.row) : "-1";
        groups.set(id, chooser);
      }
      const chooser = groups.get(id);
      const row = node(root, "label"),
        box = node(row, "input"),
        value = node(row, "span");
      box.type = "checkbox";
      const change = () => {
        box.checked = false;
        const t = suggest({ ...f, row: +chooser.value }, p);
        value.textContent = f.label + " — " + t;
        row.hidden = !fits(f, t);
        box.value = t;
      };
      chooser.addEventListener("change", change);
      change();
      choices.push({ f, box, get: () => box.value });
      continue;
    }
    const text = suggest(f, p);
    const narrative =
      !f.value &&
      !f.combo &&
      ["text", "textarea"].includes(f.type) &&
      f.question &&
      (/\?|^(describe|explain|tell |why |how |what |please |give )/i.test(
        f.question,
      ) ||
        (f.type === "textarea" && !text));
    if (narrative) {
      questions.push({ f, text });
      continue;
    }
    if (!text || !fits(f, text)) continue;
    const row = node(root, "label"),
      box = node(row, "input");
    box.type = "checkbox";
    row.append(" " + f.label + " — " + text);
    choices.push({ f, box, get: () => text });
  }
  if (!choices.length && !questions.length) {
    statusMsg(
      fields.length
        ? "No matching empty fields. Check your verified profile, review required fields above and rescan after the next step."
        : "No accessible fields found. Open the application form, wait for it to load and review again. Embedded third-party forms may need to be opened in their own tab.",
    );
    return;
  }
  const drafts = [];
  if (questions.length) {
    node(root, "h2", "Screening questions");
    const style = select(root, [
      ["Auto", "Automatic style"],
      ["STAR", "STAR example"],
      ["Direct", "Direct answer"],
    ]);
    const generate = async (d, fresh) => {
      const { area, feedback, box } = d;
      if (area.disabled) return;
      box.disabled = true;
      box.checked = false;
      area.disabled = true;
      feedback.textContent = "Drafting locally…";
      try {
        const result = await api("screen", {
          ...d.prompt,
          style: style.value,
          fresh,
        });
        if (version !== generation) return;
        feedback.textContent = result.method;
        d.proof.textContent = result.evidence.join("\n");
        if (result.answer) area.value = result.answer;
        d.count();
      } catch (err) {
        feedback.textContent =
          "Draft unavailable. Review your connection and retry.";
        throw err;
      } finally {
        area.disabled = false;
        d.count();
      }
    };
    button(root, "Draft unanswered questions", async () => {
      for (const d of drafts)
        if (!d.area.value.trim() && version === generation)
          await generate(d, false);
    });
    for (const { f, text } of questions) {
      const card = node(root, "article");
      node(card, "strong", f.question);
      const area = node(card, "textarea");
      area.rows = 5;
      area.value = text;
      area.setAttribute("aria-label", f.question);
      const meter = node(card, "small"),
        feedback = node(card, "p", text ? "Saved answer" : "");
      const proof = node(card, "small");
      const label = node(card, "label"),
        box = node(label, "input");
      box.type = "checkbox";
      label.append(" Reviewed · include in selection");
      const count = () => {
        box.checked = false;
        box.disabled = !fits(f, area.value);
        meter.textContent =
          area.value.length +
          (f.characters ? "/" + f.characters : "") +
          " characters · " +
          (area.value.trim().match(/\S+/g) || []).length +
          (f.words ? "/" + f.words : "") +
          " words";
        meter.className = area.value && box.disabled ? "warn" : "";
      };
      area.oninput = count;
      count();
      const d = {
        f,
        area,
        box,
        feedback,
        proof,
        count,
        prompt: {
          job,
          question: f.question,
          words: Math.min(10000, f.words),
          characters: Math.min(50000, f.characters),
        },
      };
      button(card, "Generate new answer", () => generate(d, true));
      drafts.push(d);
      choices.push({ f, box, get: () => area.value });
    }
    button(root, "Save reviewed answers for reuse", async () => {
      const items = drafts
        .filter((d) => d.box.checked)
        .map((d) => ({ ...d.prompt, answer: d.area.value }));
      if (!items.length) throw Error("Check the reviewed answers first.");
      await api("review", { items });
      statusMsg("Saved " + items.length + " answers for this job.");
    });
  }
  button(
    root,
    "Fill selected fields",
    async () => {
      const entries = choices
        .filter((c) => c.box.checked && !c.box.disabled && fits(c.f, c.get()))
        .map((c) => ({ id: c.f.id, text: c.get() }));
      if (!entries.length) throw Error("Select reviewed fields first.");
      if (version !== generation || (await active()).id !== tab.id)
        throw Error("Page changed. Review again.");
      const result = await send(tab.id, "apply", {
        entries,
        scanId: page.scanId,
      });
      if (version !== generation) return;
      statusMsg(
        "Filled " +
          result.filled +
          " · skipped " +
          result.skipped +
          ". Check the form and rescan before continuing.",
      );
    },
    "primary",
  );
  statusMsg("Review each suggestion. Only checked values will be filled.");
}
$("scan").onclick = action(review);
watch();
setInterval(watch, 1500);
