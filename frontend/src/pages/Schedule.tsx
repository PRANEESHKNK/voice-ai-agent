import { useCallback, useState } from "react";
import { api, type Decision, type ScheduleCell } from "../api";
import { Loading, PageHead, Problem, Tag, useData, words, type Tone } from "../shared";

const LABEL: Record<ScheduleCell["state"], [string, Tone]> = {
  confirmed: ["Confirmed", "good"], held: ["Held, not confirmed", "wait"], review: ["With staff", "bad"], free: ["Free", "off"], off: ["Not working", "off"],
};

export function Schedule() {
  const { data, error, setData, setError } = useData(useCallback(() => api.schedule(), []));
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [busy, setBusy] = useState(false);
  if (!data) return error ? <Problem text={error} /> : <Loading />;
  const build = async () => {
    setBusy(true);
    try { const r = await api.buildSchedule(); setData(r.schedule); setDecisions(r.decisions); setError(""); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  };
  const name = (id?: string) => data.technicians.find((t) => t.id === id)?.name ?? "";
  const date = new Date(`${data.visit_date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
  return (
    <>
      <PageHead title="Technician schedule" intro={`${date}. One technician can hold only one visit in each slot.`}><button className="button" disabled={busy} onClick={build}>{busy ? "Building…" : "Build schedule"}</button></PageHead>
      <Problem text={error} />
      <div className="scroll"><table className="board">
        <thead><tr><th>Technician</th>{data.time_slots.map((s) => <th key={s}>{s}</th>)}</tr></thead>
        <tbody>{data.technicians.map((t) => <tr key={t.id}><th scope="row">{t.name}<small>{t.id}, {t.zone} zone</small></th>
          {t.slots.map((c) => <td key={c.time_slot} className={c.state} title={c.reason}>
            {c.customer_name && <><strong>{c.customer_name}</strong><small>{c.appliance}, {c.zone} zone</small>{c.problem && <p>{c.problem}</p>}{c.landmark && <p>{c.landmark}</p>}</>}
            <Tag tone={LABEL[c.state][1]}>{LABEL[c.state][0]}</Tag>{c.from_waiting_list && <small>From waiting list</small>}</td>)}</tr>)}</tbody>
      </table></div>
      <section className="panel"><h2>Decisions and reasons</h2>
        {decisions.length === 0 ? <p className="quiet">Choose “Build schedule”. The Decision Agent reviews every visit, fills open slots from the waiting list, and matches technicians to zones.</p>
          : <div className="scroll"><table><thead><tr><th>Customer</th><th>Decision</th><th>Technician</th><th>Slot</th><th>Reason</th></tr></thead>
            <tbody>{decisions.map((d, i) => <tr key={i}><td>{d.customer_id === "-" ? "" : d.customer_id}</td><td className="nowrap">{words(d.decision)}</td><td className="nowrap">{name(d.technician_id)}</td><td className="nowrap">{d.time_slot}</td><td>{d.reason}</td></tr>)}</tbody></table></div>}
      </section>
    </>
  );
}
