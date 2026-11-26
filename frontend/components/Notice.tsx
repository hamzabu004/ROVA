"use client";

export interface NoticeData {
  kind: "error" | "warn" | "ok";
  text: string;
}

export function Notice({ notice, onClose }: { notice: NoticeData | null; onClose: () => void }) {
  if (!notice) return null;
  return (
    <div className={`notice ${notice.kind}`} role={notice.kind === "ok" ? "status" : "alert"}>
      <span>{notice.text}</span>
      <button type="button" className="link" onClick={onClose}>Dismiss</button>
    </div>
  );
}
