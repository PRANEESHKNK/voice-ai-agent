import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { Customer } from "./api";

/** Load data when a page opens. `reload` fetches it again after a change. */
export function useData<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(() => load().then((d) => { setData(d); setError(""); }).catch((e: Error) => setError(e.message)), [load]);
  useEffect(() => { void reload(); }, [reload]);
  return { data, error, reload, setData, setError };
}

export const words = (text: string) => {
  const plain = text.replaceAll("_", " ");
  return plain.charAt(0).toUpperCase() + plain.slice(1);
};

export type Tone = "good" | "wait" | "bad" | "info" | "off";

export function visitState(c: Customer): { label: string; tone: Tone } {
  if (c.status === "confirmed") return c.booked ? { label: "Confirmed", tone: "good" } : { label: "Details missing", tone: "wait" };
  const states: Record<string, { label: string; tone: Tone }> = {
    pending: { label: "To call", tone: "info" }, no_answer: { label: "No answer", tone: "wait" },
    reschedule_requested: { label: "Rescheduling", tone: "wait" }, needs_clarification: { label: "Changed mind", tone: "wait" },
    cancelled: { label: "Cancelled", tone: "off" }, human_review: { label: "With staff", tone: "bad" },
  };
  return states[c.status];
}

export const Tag = ({ tone, children }: { tone: Tone; children: ReactNode }) => <span className={`tag ${tone}`}>{children}</span>;
export const Problem = ({ text }: { text: string }) => (text ? <p className="problem" role="alert">{text}</p> : null);
export const Loading = () => <p className="quiet">Loading…</p>;

export function PageHead({ title, intro, children }: { title: string; intro: string; children?: ReactNode }) {
  return <header className="page-head"><div><h1>{title}</h1><p>{intro}</p></div>{children && <div className="actions">{children}</div>}</header>;
}
