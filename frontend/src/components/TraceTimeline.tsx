import type { TraceEvent } from "../types";

const STATUS_CLASS: Record<string, string> = {
  PASS: "trace-pass",
  FAIL: "trace-fail",
  HALT: "trace-halt",
  DEGRADED: "trace-degraded",
  WARN: "trace-warn",
  INFO: "trace-info",
};

export function TraceTimeline({ trace }: { trace: TraceEvent[] }) {
  return (
    <div className="trace">
      <h3>Decision Trace ({trace.length} checks)</h3>
      <p className="muted">
        Every check the pipeline ran, in order. This is the full audit trail behind the decision.
      </p>
      <ol className="trace-list">
        {trace.map((e) => (
          <li key={e.sequence} className={`trace-item ${STATUS_CLASS[e.status] ?? ""}`}>
            <div className="trace-head">
              <span className="trace-stage">{e.stage}</span>
              <span className="trace-check">{e.check_name}</span>
              <span className={`badge ${STATUS_CLASS[e.status]}`}>{e.status}</span>
              {e.confidence_delta !== 0 && (
                <span className="trace-delta">
                  conf {e.confidence_delta > 0 ? "+" : ""}
                  {e.confidence_delta.toFixed(2)}
                </span>
              )}
            </div>
            <div className="trace-detail">{e.detail}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}
