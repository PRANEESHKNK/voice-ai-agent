import { useCallback, useState } from "react";
import { api, type Handoff } from "../api";
import { Loading, PageHead, Problem, Tag, useData, words } from "../shared";

const SLOTS = ["10:00-12:00", "12:00-14:00", "14:00-16:00", "16:00-18:00"];

function Case({ item, onDone }: { item: Handoff; onDone: () => void }) {
  const [slot, setSlot] = useState(item.held_slot ?? SLOTS[0]);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (action: "book" | "cancel") => {
    setBusy(true);
    try { await api.resolve(item.id, { action, time_slot: action === "book" ? slot : undefined, note }); onDone(); } catch (e) { setProblem((e as Error).message); setBusy(false); }
  };
  const details = Object.entries(item.details ?? {}).filter(([k, v]) => ["appliance_problem", "address_landmark", "preferred_time_slot"].includes(k) && v);
  return (
    <article className={`case ${item.priority} ${item.status}`}>
      <header><h2>{item.customer_name}<small>{item.customer_id}{item.phone && `, ${item.phone}`}</small></h2>
        <Tag tone={item.status === "resolved" ? "good" : item.priority === "urgent" ? "bad" : "wait"}>{item.status === "resolved" ? "Resolved" : words(item.priority)}</Tag></header>
      <p className="reason">{item.reason}</p>
      <dl>
        {item.appliance && <div><dt>Appliance</dt><dd>{item.appliance}</dd></div>}
        {item.held_slot && <div><dt>Slot on hold</dt><dd>{item.held_slot}</dd></div>}
        {item.customer_words && <div><dt>Last words</dt><dd>“{item.customer_words}”</dd></div>}
        {details.map(([k, v]) => <div key={k}><dt>{words(k)}</dt><dd>{String(v)}</dd></div>)}
        {item.status === "resolved" && <div><dt>Staff decision</dt><dd>{item.resolution === "book" ? "Visit booked" : "Visit cancelled"}{item.resolution_note && `: ${item.resolution_note}`}</dd></div>}
      </dl>
      {item.status === "open" && item.appointment_id && <div className="resolve">
        <label>Slot<select value={slot} onChange={(e) => setSlot(e.target.value)}>{SLOTS.map((s) => <option key={s}>{s}</option>)}</select></label>
        <label className="grow">Note<input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="What did you agree with the customer?" /></label>
        <button className="button" disabled={busy} onClick={() => act("book")}>Book visit</button><button className="plain" disabled={busy} onClick={() => act("cancel")}>Cancel visit</button>
      </div>}
      <Problem text={problem} />
    </article>
  );
}

export function Handoffs() {
  const { data, error, reload } = useData(useCallback(() => api.handoffs(), []));
  if (!data) return error ? <Problem text={error} /> : <Loading />;
  const open = data.filter((h) => h.status === "open").length;
  return (
    <>
      <PageHead title="Human handoff" intro={open ? `${open} open ${open === 1 ? "case" : "cases"}. Urgent cases come first, and only staff can book them.` : "No open cases."} />
      {data.length === 0 && <p className="quiet">Cases appear here when an agent needs a person. Try “मशीन में से जलने की बदबू आ रही है” in the call simulator.</p>}
      <div className="cases">{data.map((h) => <Case key={h.id + h.status} item={h} onDone={reload} />)}</div>
    </>
  );
}
