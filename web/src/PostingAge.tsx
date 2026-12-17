// Convert posting dates into the age used by the older-than-a-week badge and filter. Age alone
// does not establish that a listing closed.
import { day } from "./api";
export function oldPostingAge(posted?: string) {
  const date = posted?.slice(0, 10);
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
  const stamp = Date.parse(date);
  if (
    !Number.isFinite(stamp) ||
    new Date(stamp).toISOString().slice(0, 10) !== date
  )
    return null;
  const age = (Date.parse(day(new Date())) - stamp) / 86400000;
  return age > 7 ? age : null;
}

export function PostingAge({ posted }: { posted?: string }) {
  const age = oldPostingAge(posted);
  if (!age) return null;
  const date = posted?.slice(0, 10);
  return (
    <span className="postingAge" title={`Posted ${date} · ${age} days ago`}>
      Over 1 week old
    </span>
  );
}
