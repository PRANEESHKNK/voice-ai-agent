// Every request to the backend goes through this file.

export type Slot = string;
export type Status = "pending" | "confirmed" | "reschedule_requested" | "needs_clarification" | "no_answer" | "cancelled" | "human_review";

export interface Health { postgres: boolean; mongo: boolean; language_engine: string; embeddings: string; langsmith: boolean; visit_date: string }
export interface Customer {
  id: string; name: string; phone: string; zone: string; language: string; appliance: string; time_slot: Slot; status: Status;
  status_reason: string | null; booked: boolean; source: string; call_attempts: number; next_call_after: string | null; opted_out: boolean;
}
export interface Decision { customer_id: string; decision: string; reason: string; technician_id?: string; time_slot?: Slot; agent?: string }
export interface Dashboard {
  total: number; confirmed: number; cancelled: number; pending: number; human_review: number; waiting_list: number; opted_out: number;
  recent_responses: { customer: string; type: string; raw: string | null; interpreted_as: string; at: string }[];
  recent_decisions: Decision[];
}
export interface Message { role: "agent" | "customer"; text: string; type?: string; sources?: string[] }
export interface Retrieved { id: string; title: string; file: string; score: number }
export interface Call {
  call_id: string; customer_id: string; attempt: number | null; status: "waiting_for_customer" | "ended"; outcome: string | null;
  language: string | null; messages: Message[]; details: Record<string, unknown> | null; handoff: { code: string; reason: string; priority: string } | null;
  decisions: Decision[]; path: { node: string; note: string; at: string }[]; engine: string;
  retrievals: { question: string; answered: boolean; sources: string[]; retrieved: Retrieved[] }[];
}
export interface CallSummary { call_id: string; customer_id: string; outcome: string; attempt: number; turns: number; at: string }
export interface Workflow { nodes: string[]; edges: { from: string; to: string; conditional: boolean }[]; mermaid: string }
export interface ScheduleCell {
  time_slot: Slot; state: "off" | "free" | "held" | "confirmed" | "review"; customer_id?: string; customer_name?: string; zone?: string;
  appliance?: string; problem?: string | null; landmark?: string | null; from_waiting_list?: boolean; reason?: string;
}
export interface Schedule { visit_date: string; time_slots: Slot[]; technicians: { id: string; name: string; zone: string; slots: ScheduleCell[] }[] }
export interface Handoff {
  id: string; customer_id: string; customer_name: string; phone?: string; appliance?: string; held_slot?: Slot; code: string; reason: string;
  priority: "urgent" | "normal"; status: "open" | "resolved"; customer_words?: string; details?: Record<string, unknown>;
  appointment_id?: string; resolution?: string; resolution_note?: string; created_at: string;
}
export interface WaitingEntry { position: number; customer_id: string; name: string; appliance: string; acceptable_slots: Slot[]; status: string }
export interface Knowledge {
  embeddings: string;
  faq: { id: string; topic: string; question: string; question_hi: string; answer: string; answer_hi: string }[];
  prices: { id: string; appliance: string; service: string; price: string }[];
}
export interface Answer { answered: boolean; answer: string; is_price_question: boolean; sources: string[]; retrieved: Retrieved[] }
export interface Reply { type: "keypress" | "speech" | "no_answer"; value: string }

async function request<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    const API_URL = import.meta.env.VITE_API_URL || "";

    response = await fetch(`${API_URL}/api${path}`, body === undefined ? undefined : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("The backend is not reachable. Start it with: uvicorn app.main:app");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail[0].msg
      : "The backend did not answer correctly. Check that it is running on port 8000.");
  }
  return data as T;
}

export const api = {
  health: () => request<Health>("/health"),
  dashboard: () => request<Dashboard>("/dashboard"),
  customers: () => request<Customer[]>("/customers"),
  waitingList: () => request<WaitingEntry[]>("/waiting-list"),
  startCall: (customer_id: string) => request<Call>("/calls", { customer_id }),
  reply: (id: string, reply: Reply) => request<Call>(`/calls/${id}/reply`, reply),
  call: (id: string) => request<Call>(`/calls/${id}`),
  calls: () => request<CallSummary[]>("/calls"),
  workflow: () => request<Workflow>("/workflow"),
  schedule: () => request<Schedule>("/schedule"),
  buildSchedule: () => request<{ schedule: Schedule; decisions: Decision[] }>("/schedule/generate", {}),
  handoffs: () => request<Handoff[]>("/handoffs"),
  resolve: (id: string, body: { action: "book" | "cancel"; time_slot?: Slot; note: string }) => request<{ reason: string }>(`/handoffs/${id}/resolve`, body),
  knowledge: () => request<Knowledge>("/knowledge"),
  ask: (question: string) => request<Answer>("/knowledge/ask", { question }),
  reset: () => request<unknown>("/demo/reset", {}),
};
