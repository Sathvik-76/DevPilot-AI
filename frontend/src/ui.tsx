// The small pieces that every page uses, so a button or a card looks the same everywhere.
import type { ComponentProps, ReactNode } from "react";
import type { Status } from "./api";

export function Button({ quiet, className = "", ...rest }: ComponentProps<"button"> & { quiet?: boolean }) {
  const look = quiet
    ? "border-line bg-panel text-ink enabled:hover:border-accent"
    : "border-accent bg-accent text-on-accent enabled:hover:opacity-90";
  return (
    <button className={`rounded-md border px-3.5 py-1.5 text-sm font-medium disabled:opacity-50 ${look} ${className}`} {...rest} />
  );
}

export function Card({ title, aside, children }: { title?: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-panel p-4 sm:p-5">
      {title && (
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h2 className="font-semibold">{title}</h2>
          {aside && <div className="text-sm text-muted">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export const STATUS: Record<Status, string> = {
  running: "Running",
  waiting_for_approval: "Waiting for you",
  unfinished: "Stopped before the end",
  finished: "Finished",
};

const STATUS_LOOK: Record<Status, string> = {
  running: "bg-accent-soft text-accent",
  waiting_for_approval: "bg-risky-soft text-risky",
  unfinished: "bg-bug-soft text-bug",
  finished: "border border-line text-muted",
};

// The sandbox says one of these two when tests really ran (backend/app/sandbox.py). The run itself can still finish.
const testsNeverRan = (testStatus = "") => !["", "passed", "test_failure"].includes(testStatus);

export function StatusBadge({ status, testStatus }: { status: Status; testStatus?: string }) {
  const incomplete = status === "finished" && testsNeverRan(testStatus);
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${incomplete ? "bg-risky-soft text-risky" : STATUS_LOOK[status]}`}>
      <span className={`size-1.5 rounded-full bg-current ${status === "running" ? "motion-safe:animate-pulse" : ""}`} />
      {incomplete ? "Finished, no tests ran" : STATUS[status]}
    </span>
  );
}

export type TabItem = { name: string; content: ReactNode };

export function Tabs({ tabs, open, onOpen }: { tabs: TabItem[]; open: string; onOpen: (name: string) => void }) {
  return (
    <div className="flex flex-wrap gap-x-5 border-b border-line" role="group" aria-label="Show">
      {tabs.map(({ name }) => (
        <button
          key={name}
          aria-pressed={name === open}
          onClick={() => onOpen(name)}
          className="-mb-px border-b-2 border-transparent py-2 text-sm font-medium text-muted hover:text-ink aria-pressed:border-accent aria-pressed:text-ink"
        >
          {name}
        </button>
      ))}
    </div>
  );
}
