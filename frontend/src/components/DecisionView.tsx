import type { PipelineResult } from "../types";
import { TraceTimeline } from "./TraceTimeline";

const DECISION_CLASS: Record<string, string> = {
  APPROVED: "d-approved",
  PARTIAL: "d-partial",
  REJECTED: "d-rejected",
  MANUAL_REVIEW: "d-manual",
};

const rupee = (n: number) => `₹${n.toLocaleString("en-IN")}`;

export function DecisionView({ result }: { result: PipelineResult }) {
  if (result.outcome_type === "DOCUMENT_ISSUE") {
    return (
      <div className="decision-view">
        <div className="banner banner-issue">
          <h2>Document Problem &mdash; Stopped Before Adjudication</h2>
          <p className="issue-message">{result.document_issue_message}</p>
        </div>
        <TraceTimeline trace={result.trace} />
      </div>
    );
  }

  const d = result.decision!;
  return (
    <div className="decision-view">
      <div className={`banner ${DECISION_CLASS[d.decision]}`}>
        <div className="banner-top">
          <h2>{d.decision.replace("_", " ")}</h2>
          <div className="confidence">
            <span>Confidence</span>
            <strong>{(d.confidence_score * 100).toFixed(0)}%</strong>
          </div>
        </div>
        <div className="amounts">
          <div>
            <span className="muted">Claimed</span>
            <strong>{rupee(d.claimed_amount)}</strong>
          </div>
          <div>
            <span className="muted">Approved</span>
            <strong>{rupee(d.approved_amount)}</strong>
          </div>
          {d.rejection_reasons.length > 0 && (
            <div>
              <span className="muted">Reasons</span>
              <strong>{d.rejection_reasons.join(", ")}</strong>
            </div>
          )}
        </div>
      </div>

      {d.degraded && (
        <div className="alert alert-warn">
          Processed in a degraded state ({result.degraded_stages.join(", ")}). Confidence
          reduced; manual review recommended.
        </div>
      )}

      {d.financial_breakdown && (
        <section className="card">
          <h3>Financial Breakdown</h3>
          <table className="fin-table">
            <tbody>
              {d.financial_breakdown.steps.map((s, i) => (
                <tr key={i} className={s.amount < 0 ? "deduct" : ""}>
                  <td>{s.label}</td>
                  <td className="num">
                    {s.amount < 0 ? "-" : ""}
                    {rupee(Math.abs(s.amount))}
                  </td>
                  <td className="muted small">{s.note ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {d.line_item_decisions.length > 0 && (
        <section className="card">
          <h3>Line Items</h3>
          <table className="fin-table">
            <tbody>
              {d.line_item_decisions.map((li, i) => (
                <tr key={i}>
                  <td>
                    <span className={`badge ${li.covered ? "trace-pass" : "trace-fail"}`}>
                      {li.covered ? "COVERED" : "REJECTED"}
                    </span>{" "}
                    {li.description}
                  </td>
                  <td className="num">{rupee(li.amount)}</td>
                  <td className="muted small">{li.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {d.reasons.length > 0 && (
        <section className="card">
          <h3>Explanation</h3>
          <ul className="reasons">
            {d.reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </section>
      )}

      {d.notes.length > 0 && (
        <section className="card">
          <h3>Notes</h3>
          <ul className="reasons">
            {d.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </section>
      )}

      <TraceTimeline trace={result.trace} />
    </div>
  );
}
