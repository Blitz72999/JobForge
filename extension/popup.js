// Coordinate one-time actions from the toolbar. Tab messages go to content.js while workspace
// requests go to the paired desktop API.
const $ = (id) => document.getElementById(id);
const statusMsg = (t) => ($("status").textContent = t);
let tab;
const send = (type, entries) =>
  browser.tabs.sendMessage(tab.id, { type, entries });
// Send extension requests to the local server with the stored pairing credentials.
async function api(path, data) {
  const { token } = await browser.storage.local.get("token");
  if (!token) throw Error("Pair with JobForge first.");
  const res = await fetch("http://localhost:3000/api/ext/" + path, {
    method: data ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw Error(
      res.status === 409
        ? "Already imported."
        : res.status === 403
          ? "Check your key and Advanced assisted setting."
          : "Review the page and try again.",
    );
  return res.json();
}
const wrap = (fn) => async () => {
  try {
    await fn();
  } catch (e) {
    statusMsg(e.message);
  }
};
wrap(async () => {
  [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  $("pair").open = !(await browser.storage.local.get("token")).token;
  try {
    await browser.tabs.executeScript(tab.id, { file: "content.js" });
  } catch {
    statusMsg("Page access unavailable. Use Review or paste posting.");
    return;
  }
  $("platform").textContent = await send("source");
  $("pair").open = !(await browser.storage.local.get("token")).token;
})();
$("save").onclick = wrap(async () => {
  await browser.storage.local.set({ token: $("key").value.trim() });
  $("key").value = "";
  $("pair").open = false;
  statusMsg("Key saved locally.");
});
function button(text, action) {
  const b = document.createElement("button");
  b.textContent = text;
  b.onclick = wrap(action);
  $("list").append(b);
}
// Ask the active tab for posting details and prepare them for user review.
async function capture() {
  try {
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
