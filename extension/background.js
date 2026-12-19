// A persistent Firefox background page owns the paired key. Only a top-level
// job route on an opted-in host may trigger a lookup. Never forward tracking
// strings, form fields, or a whole page to the local desktop.
const tasks = new Map();
function postingPath(raw) {
  try {
    const url = new URL(raw);
    if (url.protocol !== "https:" || url.port || url.username || url.password)
      return "";
    if (
      !/\/(?:jobs?|companies|positions|careers|postings|job-detail)\//i.test(
        url.pathname,
      ) &&
      !["jobs.lever.co", "jobs.ashbyhq.com"].includes(url.hostname)
    )
      return "";
    if (
      /\/(?:apply|application|account|login|profile|search)(?:\/|$)/i.test(
        url.pathname,
      )
    )
      return "";
    // Some single-page views keep the old route while another job opens.
    const selected = url.searchParams.get("currentJobId");
    if (selected && !url.pathname.replace(/\/+$/, "").endsWith(selected))
      return "";
    return url.origin + url.pathname;
  } catch {
    return "";
  }
}
async function allowed(tabId, path) {
  const tab = await browser.tabs.get(tabId);
  if (tab.incognito || postingPath(tab.url) !== path) return false;
  const { autoSites = [], token } = await browser.storage.local.get([
    "autoSites",
    "token",
  ]);
  const origin = new URL(path).origin;
  return (
    !!token &&
    autoSites.includes(origin) &&
    browser.permissions.contains({ origins: [origin + "/*"] })
  );
}
async function recover(id, path, task) {
  const current = async () =>
    tasks.get(id) === task && (await allowed(id, path));
  if (!(await current())) return;
  const check = await api("description/check", { url: path });
  if (!check.needed || !(await current())) return;
  await browser.tabs.executeScript(id, { file: "content.js", frameId: 0 });
  // Let client-rendered sites finish replacing their teaser. Stop on
  // navigation, revoked access, or the first accepted improvement.
  let last = "";
  for (const delay of [800, 1800, 3800, 8500]) {
    await new Promise((done) => setTimeout(done, delay));
    if (!(await current())) return;
    const data = await browser.tabs.sendMessage(
      id,
      { type: "savedDescription", path },
      { frameId: 0 },
    );
    if (!data?.description || data.description === last || !(await current()))
      continue;
    last = data.description;
    const result = await api("description", {
      url: path,
      title: data.title,
      company: data.company,
      description: last,
    });
    if (result.updated) {
      if (await current())
        await browser.browserAction.setBadgeText({ tabId: id, text: "✓" });
      return;
    }
  }
}
function watch(tab) {
  const id = tab.id;
  tasks.delete(id);
  const path = postingPath(tab.url);
  if (!path || tab.incognito) return;
  const task = {};
  tasks.set(id, task);
  recover(id, path, task)
    .catch(() => {
      // Closing a tab or stopping the desktop is normal. Do not store errors,
      // page text or browsing history in extension storage.
    })
    .finally(() => {
      if (tasks.get(id) === task) tasks.delete(id);
    });
}
browser.tabs.onUpdated.addListener((id, change, tab) => {
  if (change.url || change.status === "loading") {
    tasks.delete(id);
    browser.browserAction.setBadgeText({ tabId: id, text: "" }).catch(() => {});
  }
  if (change.status === "complete" || (change.url && tab.status === "complete"))
    watch(tab);
});
browser.tabs.onRemoved.addListener((id) => tasks.delete(id));
// Enabling from the popup also checks the active page without a reload.
browser.runtime.onMessage.addListener((msg, sender) => {
  if (msg.type === "checkActivePosting" && !sender.tab)
    return browser.tabs
      .query({ active: true, currentWindow: true })
      .then(([tab]) => {
        if (tab) watch(tab);
      });
});
