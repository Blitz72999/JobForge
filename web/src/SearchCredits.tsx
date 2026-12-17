// Display provider usage from the workspace. This panel explains recorded consumption without
// issuing another paid job search.
import { useEffect, useState } from "react";
import { request, type Data } from "./api";

export function SearchCredits({
  settings,
  name = "JSearch",
  busy = false,
  manage,
}: {
  settings: Data;
  name?: string;
  busy?: boolean;
  manage?: () => void;
}) {
  const [usage, show] = useState<Data>();
  useEffect(() => {
    let active = true;
    async function update() {
      try {
        const result = await request("search/budget?name=" + name);
        if (active) show(result);
      } catch {
        if (active) show(undefined);
      }
    }
    update();
    const timer = setInterval(update, busy ? 3000 : 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [busy, settings, name]);
  if (!usage) return null;
  const adzuna = name === "Adzuna";
  const title = adzuna ? "Adzuna requests" : "JSearch credits";
  const trial = adzuna && settings.AdzunaPlan === "Free";
  const limit = settings[name + "Period"];
  const num = (n: number) => n.toLocaleString("en-US");
  return (
    <section className="card creditPanel" aria-label={title}>
      <div className="between">
        <h2>{title}</h2>
        {manage && (
          <button className="link" onClick={manage}>
            Manage limits
          </button>
        )}
      </div>
      <div className="creditGrid">
        <div>
          <small>Available today</small>
          <strong>{num(usage.remaining)}</strong>
          <progress
            aria-label="Today’s usage"
            max={usage.allowance || 1}
            value={usage.today}
          />
          <small>
            {num(usage.today)} reserved · {num(usage.allowance)} budget
          </small>
        </div>
        <div>
          <small>{trial ? "Trial calls left" : "Remaining in 31 days"}</small>
          <strong>{num(usage.periodRemaining)}</strong>
          <progress
            aria-label={trial ? "Trial usage" : "31-day usage"}
            max={limit || 1}
            value={usage.period}
          />
          <small>
            {num(usage.period)} reserved · {num(limit)} limit
          </small>
        </div>
        <div>
          {trial ? (
            <>
              <small>Trial limit</small>
              <strong>25</strong>
              <small>One-time allowance</small>
            </>
          ) : (
            <>
              <small>Projected 31-day use</small>
              <strong>{num(usage.projected)}</strong>
              <small>At today’s full budget</small>
            </>
          )}
        </div>
      </div>
      <p>
        {adzuna && !trial && (
          <>
            {num(usage.week)} of {num(settings.AdzunaWeek)} requests in 7 days ·{" "}
            {num(settings.AdzunaMinute)} per minute.{" "}
          </>
        )}
        JobForge estimates from local reservations. Check your provider for
        actual billing.
      </p>
    </section>
  );
}
