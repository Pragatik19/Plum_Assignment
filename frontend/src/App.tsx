import { useEffect, useState } from "react";
import { api } from "./api";
import { DecisionView } from "./components/DecisionView";
import type { ClaimSummary, Member, PipelineResult, TestCase } from "./types";

type Tab = "submit" | "claims";

export default function App() {
  const [tab, setTab] = useState<Tab>("submit");
  const [llm, setLlm] = useState<boolean | null>(null);
  const [result, setResult] = useState<PipelineResult | null>(null);

  useEffect(() => {
    api.health().then((h) => setLlm(h.llm_enabled)).catch(() => setLlm(null));
  }, []);

  return (
    <div className="app">
      <header>
        <div>
          <h1>Plum Claims Processing</h1>
          <p className="muted">Multi-agent adjudication with full decision traces</p>
        </div>
        <div className="header-right">
          <span className={`pill ${llm ? "pill-on" : "pill-off"}`}>
            LLM: {llm === null ? "?" : llm ? "Groq online" : "offline (deterministic)"}
          </span>
          <nav>
            <button className={tab === "submit" ? "active" : ""} onClick={() => setTab("submit")}>
              Submit
            </button>
            <button className={tab === "claims" ? "active" : ""} onClick={() => setTab("claims")}>
              Claims
            </button>
          </nav>
        </div>
      </header>

      <main>
        {tab === "submit" ? (
          <div className="two-col">
            <SubmitPanel onResult={setResult} />
            <div className="result-col">
              {result ? (
                <DecisionView result={result} />
              ) : (
                <div className="empty">Submit a claim or run a sample case to see the decision and trace.</div>
              )}
            </div>
          </div>
        ) : (
          <ClaimsPanel onOpen={setResult} switchToSubmit={() => setTab("submit")} />
        )}
      </main>
    </div>
  );
}

function SubmitPanel({ onResult }: { onResult: (r: PipelineResult) => void }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [policy, setPolicy] = useState<any>(null);
  const [cases, setCases] = useState<TestCase[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState({
    member_id: "EMP001",
    claim_category: "CONSULTATION",
    treatment_date: "2024-11-01",
    claimed_amount: 1500,
    hospital_name: "",
    ytd_claims_amount: 0,
    simulate_component_failure: false,
  });
  const [files, setFiles] = useState<FileList | null>(null);

  useEffect(() => {
    api.members().then(setMembers).catch(() => {});
    api.policy().then(setPolicy).catch(() => {});
    api.testCases().then((d) => setCases(d.test_cases)).catch(() => {});
  }, []);

  async function runSample(tc: TestCase) {
    setBusy(true);
    setError(null);
    try {
      onResult(await api.submit(tc.input));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitForm(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (files && files.length > 0) {
        const fd = new FormData();
        fd.append("member_id", form.member_id);
        fd.append("policy_id", "PLUM_GHI_2024");
        fd.append("claim_category", form.claim_category);
        fd.append("treatment_date", form.treatment_date);
        fd.append("claimed_amount", String(form.claimed_amount));
        if (form.hospital_name) fd.append("hospital_name", form.hospital_name);
        fd.append("ytd_claims_amount", String(form.ytd_claims_amount));
        fd.append("simulate_component_failure", String(form.simulate_component_failure));
        Array.from(files).forEach((f) => fd.append("files", f));
        onResult(await api.submitFiles(fd));
      } else {
        onResult(
          await api.submit({
            member_id: form.member_id,
            policy_id: "PLUM_GHI_2024",
            claim_category: form.claim_category,
            treatment_date: form.treatment_date,
            claimed_amount: form.claimed_amount,
            hospital_name: form.hospital_name || null,
            ytd_claims_amount: form.ytd_claims_amount,
            simulate_component_failure: form.simulate_component_failure,
            documents: [],
          })
        );
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const cats = policy ? Object.keys(policy.categories) : [];

  return (
    <div className="submit-col">
      <section className="card">
        <h3>Run a Sample Case</h3>
        <p className="muted">The 12 assignment scenarios. One click runs the full pipeline.</p>
        <div className="case-grid">
          {cases.map((tc) => (
            <button key={tc.case_id} className="case-btn" disabled={busy} onClick={() => runSample(tc)}>
              <strong>{tc.case_id}</strong>
              <span>{tc.case_name}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="card">
        <h3>Submit a New Claim</h3>
        <form onSubmit={submitForm} className="form">
          <label>
            Member
            <select
              value={form.member_id}
              onChange={(e) => setForm({ ...form, member_id: e.target.value })}
            >
              {members.map((m) => (
                <option key={m.member_id} value={m.member_id}>
                  {m.member_id} - {m.name} ({m.relationship})
                </option>
              ))}
            </select>
          </label>
          <label>
            Category
            <select
              value={form.claim_category}
              onChange={(e) => setForm({ ...form, claim_category: e.target.value })}
            >
              {cats.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <div className="row">
            <label>
              Treatment date
              <input
                type="date"
                value={form.treatment_date}
                onChange={(e) => setForm({ ...form, treatment_date: e.target.value })}
              />
            </label>
            <label>
              Claimed amount (₹)
              <input
                type="number"
                value={form.claimed_amount}
                onChange={(e) => setForm({ ...form, claimed_amount: Number(e.target.value) })}
              />
            </label>
          </div>
          <div className="row">
            <label>
              Hospital (optional)
              <input
                value={form.hospital_name}
                placeholder="e.g. Apollo Hospitals"
                onChange={(e) => setForm({ ...form, hospital_name: e.target.value })}
              />
            </label>
            <label>
              YTD claims (₹)
              <input
                type="number"
                value={form.ytd_claims_amount}
                onChange={(e) => setForm({ ...form, ytd_claims_amount: Number(e.target.value) })}
              />
            </label>
          </div>
          <label>
            Documents (images / PDFs &mdash; uses Groq vision when online)
            <input type="file" multiple onChange={(e) => setFiles(e.target.files)} />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={form.simulate_component_failure}
              onChange={(e) => setForm({ ...form, simulate_component_failure: e.target.checked })}
            />
            Simulate a component failure (test graceful degradation)
          </label>
          <button type="submit" disabled={busy} className="primary">
            {busy ? "Processing..." : "Submit Claim"}
          </button>
          {!files?.length && (
            <p className="muted small">
              No files attached &rarr; uses the document hints / structured content path. Attach
              files to exercise real Groq vision OCR.
            </p>
          )}
        </form>
        {error && <div className="alert alert-error">{error}</div>}
      </section>
    </div>
  );
}

function ClaimsPanel({
  onOpen,
  switchToSubmit,
}: {
  onOpen: (r: PipelineResult) => void;
  switchToSubmit: () => void;
}) {
  const [claims, setClaims] = useState<ClaimSummary[]>([]);

  useEffect(() => {
    api.claims().then(setClaims).catch(() => {});
  }, []);

  async function open(id: string) {
    onOpen(await api.claim(id));
    switchToSubmit();
  }

  if (claims.length === 0) return <div className="empty">No claims processed yet.</div>;

  return (
    <table className="claims-table">
      <thead>
        <tr>
          <th>Claim</th>
          <th>Member</th>
          <th>Category</th>
          <th>Date</th>
          <th>Claimed</th>
          <th>Outcome</th>
          <th>Approved</th>
          <th>Conf.</th>
        </tr>
      </thead>
      <tbody>
        {claims.map((c) => (
          <tr key={c.claim_id} onClick={() => open(c.claim_id)} className="clickable">
            <td>{c.claim_id}</td>
            <td>{c.member_id}</td>
            <td>{c.claim_category}</td>
            <td>{c.treatment_date}</td>
            <td>₹{c.claimed_amount.toLocaleString("en-IN")}</td>
            <td>{c.decision ?? c.outcome_type}{c.degraded ? " ⚠" : ""}</td>
            <td>₹{c.approved_amount.toLocaleString("en-IN")}</td>
            <td>{c.confidence_score != null ? `${(c.confidence_score * 100).toFixed(0)}%` : "-"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
