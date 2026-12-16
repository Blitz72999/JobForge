import { day } from "./api";
export function PostingAge({ posted }: { posted?: string }) {
  const date = posted?.slice(0, 10);
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
  const stamp = Date.parse(date);
  if (
    !Number.isFinite(stamp) ||
    new Date(stamp).toISOString().slice(0, 10) !== date
  )
    return null;
  const age = (Date.parse(day(new Date())) - stamp) / 86400000;
  if (age <= 7) return null;
  return (
    <span className="postingAge" title={`Posted ${date} · ${age} days ago`}>
      Over 1 week old
    </span>
  );
}
