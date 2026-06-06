import type { ClaimSummary, Member, PipelineResult, TestCase } from "./types";

async function http<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => http<{ status: string; llm_enabled: boolean }>("/api/health"),
  members: () => http<Member[]>("/api/members"),
  policy: () => http<any>("/api/policy"),
  testCases: () => http<{ test_cases: TestCase[] }>("/api/test-cases"),
  claims: () => http<ClaimSummary[]>("/api/claims"),
  claim: (id: string) => http<PipelineResult>(`/api/claims/${id}`),
  submit: (payload: unknown) =>
    http<PipelineResult>("/api/claims", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  submitFiles: (form: FormData) =>
    http<PipelineResult>("/api/claims/upload", { method: "POST", body: form }),
};
