"use client";

import type { TestResult } from "@/lib/types";

export function TestResultView({ result, busy }: { result: TestResult | null; busy: boolean }) {
  if (busy) return <div className="result" role="status">Testing…</div>;
  if (!result) return null;
  const details: string[] = [];
  if (result.latency_ms != null) details.push(`${result.latency_ms} ms`);
  if (result.tokens_in != null) details.push(`${result.tokens_in} tokens in`);
  if (result.tokens_out != null) details.push(`${result.tokens_out} out`);
  if (result.dimensions != null) details.push(`${result.dimensions} dimensions`);
  if (result.sent_image) details.push("sent a test image");
  return (
    <div className={`result ${result.ok ? "ok" : "fail"}`} role="status">
      <strong>{result.ok ? "Test passed" : "Test failed"}</strong>
      <span>{result.message}</span>
      {result.reply !== undefined && result.reply !== "" && <span>Reply: “{result.reply}”</span>}
      {details.length > 0 && <span className="muted">{details.join(", ")}</span>}
    </div>
  );
}
