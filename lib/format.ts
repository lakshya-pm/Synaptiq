const shortDate = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const clock = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

export const formatDate = (iso: string) => shortDate.format(new Date(iso));

export function formatTime(iso: string): string {
  const date = new Date(iso);
  return date.toDateString() === new Date().toDateString() ? clock.format(date) : shortDate.format(date);
}

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** 0 → "Day 1", 72 → "3 days later" */
export function waitLabel(hours: number, first: boolean): string {
  return first ? "Day 1" : `${count(Math.max(1, Math.round(hours / 24)), "day")} later, if there is no reply`;
}
