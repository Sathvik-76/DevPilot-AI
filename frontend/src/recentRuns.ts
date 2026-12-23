// The API has no list of runs, so this browser remembers the ones it started. Only the id and a label, no code.
type RecentRun = { id: string; label: string };
const KEY = "devpilot-runs";

export function recentRuns(): RecentRun[] {
  return JSON.parse(localStorage.getItem(KEY) ?? "[]");
}

export function openRun(id: string, label: string) {
  const time = new Date().toLocaleTimeString([], { timeStyle: "short" }); // tells runs with the same task apart
  localStorage.setItem(KEY, JSON.stringify([{ id, label: `${time} ${label}` }, ...recentRuns()].slice(0, 5)));
  location.hash = `#/run/${id}`;
}
