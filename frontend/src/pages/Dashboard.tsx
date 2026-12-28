import { useCallback } from "react";
import { api } from "../api";
import { Loading, PageHead, Problem, Tag, useData, visitState, words } from "../shared";

export function Dashboard() {
  const load = useCallback(async () => {
    const [stats, customers, waiting] = await Promise.all([api.dashboard(), api.customers(), api.waitingList()]);
    return { stats, customers, waiting };
  }, []);
  const { data, error } = useData(load);
  if (!data) return <>{error ? <Problem text={error} /> : <Loading />}</>;
  const { stats, customers, waiting } = data;
  const parts = [
    { label: "Confirmed", value: stats.confirmed, tone: "good" }, { label: "Pending calls", value: stats.pending, tone: "info" },
    { label: "Human escalations", value: stats.human_review, tone: "bad" }, { label: "Cancelled", value: stats.cancelled, tone: "off" },
  ];
  return (
    <>
      <PageHead title="Tomorrow's visits" intro="Every number here is read from the databases."><a className="button" href="#simulator">Call a customer</a></PageHead>
      <section className="summary" aria-label="Visit summary">
        <div className="bar">{parts.filter((p) => p.value > 0).map((p) => <span key={p.label} className={p.tone} style={{ flexGrow: p.value }} />)}</div>
        <dl>
          <div><dt>Total appointments</dt><dd>{stats.total}</dd></div>
          {parts.map((p) => <div key={p.label} className={p.tone}><dt>{p.label}</dt><dd>{p.value}</dd></div>)}
        </dl>
      </section>
      <div className="columns wide-left">
        <section className="panel">
          <h2>Visits</h2>
          <div className="scroll"><table>
            <thead><tr><th>Customer</th><th>Appliance</th><th>Slot</th><th>Calls</th><th>Status</th></tr></thead>
            <tbody>{customers.map((c) => { const s = visitState(c); return (
              <tr key={c.id}>
                <td><strong>{c.name}</strong><small>{c.id}{c.source === "waiting_list" && ", from waiting list"}{c.opted_out && ", do not call"}</small></td>
                <td>{c.appliance}</td><td className="nowrap">{c.time_slot}</td><td>{c.call_attempts}</td>
                <td><Tag tone={s.tone}>{s.label}</Tag>{c.status_reason && <small>{c.status_reason}</small>}</td>
              </tr>); })}</tbody>
          </table></div>
        </section>
        <div className="stack">
          <section className="panel">
            <h2>Latest decisions</h2>
            {stats.recent_decisions.length === 0 && <p className="quiet">No decisions yet. Call a customer to see the agents decide.</p>}
            <ul className="log">{stats.recent_decisions.map((d, i) => <li key={i}><strong>{d.customer_id !== "-" && `${d.customer_id} `}{words(d.decision)}</strong><span>{d.reason}</span></li>)}</ul>
          </section>
          <section className="panel">
            <h2>Latest customer responses</h2>
            {stats.recent_responses.length === 0 && <p className="quiet">No responses yet.</p>}
            <ul className="log">{stats.recent_responses.map((r, i) => <li key={i}><strong>{r.customer}</strong><span>{r.raw ? `“${r.raw}”` : words(r.type)}, read as {r.interpreted_as.replaceAll("_", " ")}</span></li>)}</ul>
          </section>
          <section className="panel">
            <h2>Waiting list</h2>
            <ol className="log">{waiting.map((w) => <li key={w.customer_id}><strong>{w.name}</strong><span>{w.status === "waiting" ? `Can take ${w.acceptable_slots.join(" or ")}` : words(w.status)}</span></li>)}</ol>
          </section>
        </div>
      </div>
    </>
  );
}
