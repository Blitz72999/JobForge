// Coordinate one-time actions from the toolbar. Tab messages go to content.js while workspace
// requests go to the paired desktop API.
const $ = (id) => document.getElementById(id);
const statusMsg = (t) => ($("status").textContent = t);
let tab;
const send = (type, entries) =>
  browser.tabs.sendMessage(tab.id, { type, entries });
// Validate before replacing the previous key. A successful import-only
// pairing is distinct from permission to read the profile and autofill.
async function checkConnection(candidate) {
  if ($("test").disabled) return;
  $("save").disabled = $("test").disabled = true;
  $("connection").textContent = "Checking local JobForge…";
  try {
    const info = await api("status", undefined, false, candidate);
    if (!info?.paired)
      throw Error("Update the JobForge desktop app to verify this key.");
    if (candidate) await browser.storage.local.set({ token: candidate });
    $("key").value = "";
    $("connection").textContent = !info.autofill
      ? "Paired · Imports ready. For autofill choose Advanced assisted in Settings and save."
      : !info.verified
        ? "Paired · Verify your master resume for autofill."
        : "Paired · Import and autofill ready";
    $("pair").open = false;
  } catch (error) {
    $("connection").textContent = error.message;
    $("pair").open = true;
  } finally {
    $("save").disabled = $("test").disabled = false;
  }
}
const wrap = (fn) => async () => {
  try {
    await fn();
  } catch (e) {
    statusMsg(e.message);
  }
};
wrap(async () => {
  const { token } = await browser.storage.local.get("token");
  $("pair").open = !token;
  if (token) checkConnection();
  else
    $("connection").textContent =
      "Paste the key from JobForge → Browser Extension.";
  try {
    [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    await displayAccess();
    await browser.tabs.executeScript(tab.id, { file: "content.js" });
  } catch {
    statusMsg("Page access unavailable. Use Review or paste posting.");
    return;
  }
  $("platform").textContent = await send("source");
})();
$("save").onclick = wrap(async () => {
  const candidate = $("key").value.trim();
  if (!candidate) throw Error("Paste your pairing key first.");
  statusMsg("");
  await checkConnection(candidate);
});
$("test").onclick = wrap(() => checkConnection());
$("key").onkeydown = (e) => {
  if (e.key === "Enter") $("save").click();
};
function button(text, action) {
  const b = document.createElement("button");
  b.textContent = text;
  b.onclick = wrap(action);
  $("list").append(b);
}
// Ask the active tab for posting details and prepare them for user review.
async function capture() {
  try {
    if (!tab)
      [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    return await send("posting");
  } catch {
    return {
      title: "",
      company: "",
      location: "",
      source: "Manual",
      url: "",
      description: "",
    };
  }
}
async function openPosting(j) {
  const result = await api("open", j);
  await browser.tabs.create({ url: "http://localhost:3000/#job/" + result.id });
}
$("quick").onclick = wrap(async () => {
  const j = await capture();
  if (!j.title || !j.company || !j.description || !/^https?:/.test(j.url)) {
    review(j);
    statusMsg("Fill in the missing posting details, then save.");
    return;
  }
  await openPosting(j);
});
$("import").onclick = wrap(async () => review(await capture()));
// Turn the field scan into choices that the user can check before filling the page.
function review(j) {
  $("list").replaceChildren();
  for (const field of [
    "company",
    "title",
    "location",
    "salary",
    "employment",
    "deadline",
    "url",
  ]) {
    const input = document.createElement("input");
    input.type = "text";
    input.placeholder = field;
    input.maxLength =
      field === "title" ? 250 : field === "company" ? 200 : 50000;
    input.value = j[field] || "";
    input.setAttribute("aria-label", field);
    input.oninput = () => (j[field] = input.value);
    $("list").append(input);
  }
  statusMsg("Check the posting before importing.");
  const desc = document.createElement("textarea");
  desc.rows = 6;
  desc.placeholder = "Job description and qualifications";
  desc.value = j.description || "";
  desc.oninput = () => (j.description = desc.value);
  $("list").append(desc);
  button("Open in JobForge to tailor", async () => {
    await openPosting(j);
  });
  button("Save job", async () => {
    await api("import", j);
    $("list").replaceChildren();
    statusMsg("Imported into JobForge.");
  });
}
$("side").onclick = wrap(async () => {
  await browser.sidebarAction.open();
  window.close();
});

// Optional origin grants are separate from sidebar autofill and the pairing
// key. Ask from the click itself so Firefox recognizes the user gesture.
const commonSites = [
  "linkedin.com",
  "www.linkedin.com",
  "www.jobleads.com",
  "jobleads.com",
  "talents.vaia.com",
  "www.bebee.com",
  "bebee.com",
  "newyorkprofessionalgroup.com",
  "www.newyorkprofessionalgroup.com",
  "southcarolinaprofessionalgroup.com",
  "www.southcarolinaprofessionalgroup.com",
].map((host) => "https://" + host);
function activeOrigin() {
  if (!tab?.url?.startsWith("https://") || tab.incognito) return "";
  const url = new URL(tab.url);
  return url.port ? "" : url.origin;
}
async function displayAccess() {
  const { autoSites = [] } = await browser.storage.local.get("autoSites");
  const active = activeOrigin();
  $("autoInfo").textContent = autoSites.length
    ? "Enabled on " + autoSites.map((s) => new URL(s).hostname).join(", ")
    : "Automatic updates are off.";
  $("autoSite").disabled = !active;
  $("autoSite").textContent = autoSites.includes(active)
    ? "Recheck this page"
    : "Enable this site";
  $("autoOff").disabled = !autoSites.length;
}
async function grant(sites) {
  if (!sites.length) throw Error("Open a job on a regular HTTPS tab first.");
  if (
    !(await browser.permissions.request({
      origins: sites.map((s) => s + "/*"),
    }))
  )
    throw Error("Site permission declined.");
  const { autoSites = [] } = await browser.storage.local.get("autoSites");
  await browser.storage.local.set({
    autoSites: [...new Set([...autoSites, ...sites])],
  });
  await displayAccess();
  await browser.runtime.sendMessage({ type: "checkActivePosting" });
  statusMsg(
    "A ✓ on the icon confirms an update. If text loads later, expand it and recheck this page.",
  );
}
$("autoCommon").onclick = wrap(() => grant(commonSites));
$("autoSite").onclick = wrap(() =>
  grant(activeOrigin() ? [activeOrigin()] : []),
);
$("autoOff").onclick = wrap(async () => {
  await browser.storage.local.set({ autoSites: [] });
  await displayAccess();
  statusMsg(
    "Updates stopped. You can revoke site access in Firefox’s extension settings.",
  );
});
