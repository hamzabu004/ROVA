"use client";

import type { LogEntry } from "@/lib/types";
import { timeOf } from "@/lib/words";

export function EventLog({ entries }: { entries: LogEntry[] }) {
  if (entries.length === 0) return <p className="muted small">Nothing has happened yet.</p>;
  return (
    <ol className="log" aria-live="polite" aria-relevant="additions">
      {entries.map((e, i) => (
        <li key={`${e.at}-${i}`} className={e.level}>
          <time dateTime={e.at}>{timeOf(e.at)}</time>
          <span className="src">{e.source}</span>
          <span className="msg">{e.message}</span>
        </li>
      ))}
    </ol>
  );
}
