// Collect a preferred state for discovery. The user can choose it manually when browser
// location access is unavailable.
import { useState } from "react";
import { request, type Run, type Data } from "./api";
import { stateOptions } from "./usLocation";
import { miles } from "./discovery";

export function LocationPreference({
  settings,
  run,
}: {
  settings: Data;
  run: Run;
}) {
  const [edit, setEdit] = useState(!settings.locationAsked);
  const [state, select] = useState(settings.homeState || "");
  const [message, notify] = useState("");
  const [busy, setBusy] = useState(false);
  // Turn the browser's coordinates into a state suggestion before saving a preference.
  async function detect() {
    setBusy(true);
    notify("Checking your nearest US ZIP code…");
    try {
      const { coords } = await new Promise<GeolocationPosition>(
        (resolve, reject) =>
          navigator.geolocation.getCurrentPosition(resolve, reject, {
            timeout: 10000,
          }),
      );
      const rows: [string, string, string, number, number][] = await (
        await fetch("/locations.json")
      ).json();
      let closest = "",
        min = 100;
      for (const [, , code, lat, lon] of rows) {
        const d = miles([coords.latitude, coords.longitude], [lat, lon]);
        if (d < min && stateOptions[code]) {
          min = d;
          closest = code;
        }
      }
      if (!closest) throw Error();
      select(closest);
      notify("Confirm the suggested state before saving.");
    } catch {
      notify("Location unavailable. Choose a state manually.");
    } finally {
      setBusy(false);
    }
  }
  async function save(code: string) {
    setBusy(true);
    const ok = await run(async () => {
      await request("settings", {
        ...settings,
        homeState: code,
        locationAsked: true,
      });
      return true;
    }, "Location preference saved");
    if (ok) {
      select(code);
      setEdit(false);
      notify("");
    }
    setBusy(false);
  }
  if (!edit)
    return (
      <button className="link" onClick={() => setEdit(true)}>
        {stateOptions[settings.homeState]
          ? stateOptions[settings.homeState] + " first"
          : "Set home state"}
      </button>
    );
  return (
    <section className="card pane homeState">
      <h2>Where would you like to work?</h2>
      <p>
        Choose a state to see local jobs first. JobForge saves only the state,
        never your coordinates. You can change it here anytime.
      </p>
      {!settings.homeState && settings.apiLocation && (
        <p>
          Saving a state takes priority over your default search location of{" "}
          {settings.apiLocation}.
        </p>
      )}
      <div className="toolbar">
        <select
          aria-label="Home state"
          value={state}
          disabled={busy}
          onChange={(e) => select(e.target.value)}
        >
          <option value="">Choose a state</option>
          {Object.entries(stateOptions).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
        <button className="btn" disabled={busy} onClick={detect}>
          Use my location
        </button>
        <button
          className="btn primary"
          disabled={busy || !state}
          onClick={() => save(state)}
        >
          Save state
        </button>
        <button className="link" disabled={busy} onClick={() => save("")}>
          {settings.homeState ? "Remove state" : "Skip"}
        </button>
        {settings.locationAsked && (
          <button
            className="link"
            disabled={busy}
            onClick={() => {
              select(settings.homeState || "");
              setEdit(false);
            }}
          >
            Cancel
          </button>
        )}
      </div>
      {message && <p role="status">{message}</p>}
    </section>
  );
}
