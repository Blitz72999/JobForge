// Popup and sidebar share a fixed loopback endpoint. Use a candidate key
// only for the pairing check. Never forward credentials on redirects.
async function api(path, data, blob = false, candidate) {
  const token = candidate ?? (await browser.storage.local.get("token")).token;
  if (!token)
    throw Error(
      "Open the JobForge toolbar popup and pair with your desktop app first.",
    );
  let result;
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    path === "screen" ? 600000 : 20000,
  );
  try {
    result = await fetch("http://localhost:3000/api/ext/" + path, {
      method: data ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + token,
        ...(data ? { "Content-Type": "application/json" } : {}),
      },
      body: data ? JSON.stringify(data) : undefined,
      credentials: "omit",
      redirect: "error",
      signal: controller.signal,
    });
  } catch {
    throw Error(
      "Cannot reach JobForge. Start the updated desktop app and check http://localhost:3000 on this PC.",
    );
  } finally {
    clearTimeout(timeout);
  }
  if (!result.ok) {
    const detail = (await result.json().catch(() => ({}))).detail;
    if (result.status === 403)
      throw Error(
        detail === "Enable Advanced assisted"
          ? "Imports are available. For autofill, choose Advanced assisted in JobForge Settings and save."
          : "Pairing key rejected. Generate a new key in JobForge → Browser Extension.",
      );
    if (result.status === 409 && path === "import")
      throw Error(
        "Already imported. Choose Open in JobForge to view the saved job.",
      );
    if (result.status === 404 && path === "status")
      throw Error(
        "Update and restart the JobForge desktop app to check pairing.",
      );
    if (Array.isArray(detail))
      throw Error(
        "Review " + detail.map((x) => x.loc.at(-1) + " — " + x.msg).join(", "),
      );
    throw Error(
      typeof detail === "string"
        ? detail
        : "JobForge returned HTTP " +
            result.status +
            ". Review your selection.",
    );
  }
  return blob ? result.blob() : result.json();
}
