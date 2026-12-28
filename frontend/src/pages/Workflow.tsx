import { useCallback, useEffect, useState } from "react";
import { api, type Call } from "../api";
import { Loading, PageHead, Problem, useData, words } from "../shared";

// Only the positions are fixed here. Nodes and edges come from the compiled graph.
const W = 158, H = 46;
const AT: Record<string, [number, number]> = {
  __start__: [48, 300], calling_agent: [214, 300], listen: [214, 90],
  clarification: [470, 90], detail_agent: [470, 190], answer_question: [470, 290], record_opt_out: [470, 380], save_no_answer: [470, 470], release_slot: [470, 560],
  offer_alternative: [735, 90], decision_agent: [735, 190], human_handoff: [735, 380], schedule_generation: [970, 190], __end__: [970, 380],
};
const AGENTS = new Set(["calling_agent", "detail_agent", "decision_agent"]);
// Edges that need their own way around other nodes.
const ROUTES: Record<string, string> = {
  "calling_agent>listen": "M194,277 V116", "listen>calling_agent": "M234,113 V274",
  "offer_alternative>listen": "M735,67 C735,14 214,14 214,64", "decision_agent>offer_alternative": "M735,167 V116", "detail_agent>clarification": "M470,167 V116",
  "decision_agent>human_handoff": "M735,213 V354", "answer_question>listen": "M391,280 C350,250 350,130 296,104",
  "calling_agent>__end__": "M214,323 C214,740 900,700 966,404", "save_no_answer>__end__": "M549,474 C760,480 920,470 955,403",
  "record_opt_out>__end__": "M549,392 C660,450 860,440 934,394", "release_slot>schedule_generation": "M549,566 C1000,580 1110,420 1010,216",
  "calling_agent>human_handoff": "M293,312 C360,335 600,325 658,366", "schedule_generation>__end__": "M970,213 V354",
};
const width = (n: string) => (n.startsWith("__") ? 72 : W);

function route(from: string, to: string): string {
  const custom = ROUTES[`${from}>${to}`];
  if (custom) return custom;
  const [x1, y1] = AT[from], [x2, y2] = AT[to];
  if (x2 < x1) return `M${x1 - width(from) / 2},${y1} L${x2 + width(to) / 2 + 3},${y2}`;
  const a = x1 + width(from) / 2, b = x2 - width(to) / 2 - 3, middle = (a + b) / 2;
  return `M${a},${y1} C${middle},${y1} ${middle},${y2} ${b},${y2}`;
}

export function Workflow({ callId, onCall }: { callId: string | null; onCall: (id: string) => void }) {
  const { data, error } = useData(useCallback(async () => { const [graph, calls] = await Promise.all([api.workflow(), api.calls()]); return { graph, calls }; }, []));
  const [call, setCall] = useState<Call | null>(null);
  const [problem, setProblem] = useState("");
  const shownId = callId ?? data?.calls[0]?.call_id ?? null;
  useEffect(() => { if (shownId) api.call(shownId).then(setCall).catch((e: Error) => setProblem(e.message)); }, [shownId]);
  if (!data) return error ? <Problem text={error} /> : <Loading />;

  const ended = call?.status === "ended";
  const visited = call ? ["__start__", ...call.path.map((p) => p.node), ...(ended ? ["__end__"] : ["listen"])] : [];
  const used = new Set(visited.slice(1).map((n, i) => `${visited[i]}>${n}`));
  const current = call && !ended ? "listen" : null;
  // Used edges are drawn last, so they stay on top.
  const edges = data.graph.edges.filter((e) => AT[e.from] && AT[e.to] && !(e.from === "__start__" && e.to === "decision_agent"))
    .sort((a, b) => Number(used.has(`${a.from}>${a.to}`)) - Number(used.has(`${b.from}>${b.to}`)));

  return (
    <>
      <PageHead title="Agent workflow" intro="This is the compiled LangGraph. The path of the selected call is highlighted.">
        <label className="pick">Call<select value={shownId ?? ""} onChange={(e) => onCall(e.target.value)} disabled={!data.calls.length}>
          {!data.calls.length && <option value="">No calls yet</option>}
          {data.calls.map((c) => <option key={c.call_id} value={c.call_id}>{c.customer_id}, attempt {c.attempt}: {words(c.outcome).toLowerCase()}</option>)}</select></label>
      </PageHead>
      <Problem text={problem} />
      {call && <p className="status-line"><strong>{ended ? "Finished" : "Waiting for the customer"}</strong>{ended ? `: ${words(call.outcome ?? "").toLowerCase()}` : ""}. {call.path.length} steps ran.{call.handoff && ` Handoff reason: ${call.handoff.reason}`}</p>}
      <section className="panel graph"><div className="scroll">
        <svg viewBox="0 0 1100 660" role="img" aria-label="Graph of the agent workflow">
          <defs>{["", "-used"].map((s) => <marker key={s} id={`arrow${s}`} viewBox="0 0 8 8" refX="6" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto"><path d="M0,0 L8,4 L0,8 z" className={`head${s}`} /></marker>)}</defs>
          {edges.map((e) => { const on = used.has(`${e.from}>${e.to}`); return <path key={`${e.from}>${e.to}`} d={route(e.from, e.to)} className={`edge ${on ? "used" : ""} ${e.conditional ? "conditional" : ""}`} markerEnd={`url(#arrow${on ? "-used" : ""})`} />; })}
          {data.graph.nodes.filter((n) => AT[n]).map((n) => { const [x, y] = AT[n], w = width(n); return (
            <g key={n} className={`node ${AGENTS.has(n) ? "agent" : ""} ${visited.includes(n) ? "visited" : ""} ${current === n ? "current" : ""} ${n === "human_handoff" ? "human" : ""}`}>
              <rect x={x - w / 2} y={y - H / 2} width={w} height={H} rx={n.startsWith("__") ? 23 : 6} /><text x={x} y={y + 5}>{n.startsWith("__") ? words(n.replaceAll("__", "")) : words(n)}</text></g>); })}
        </svg></div>
        <ul className="legend"><li><i className="agent" />Agent</li><li><i className="visited" />Ran in this call</li><li><i className="dashed" />Conditional route</li><li>“Build schedule” starts the same graph at the Decision agent.</li></ul>
      </section>
      <section className="panel"><h2>What each step did</h2>
        {call ? <ol className="steps two">{call.path.map((p, i) => <li key={i}><strong>{words(p.node)}</strong><span>{p.note}</span></li>)}</ol> : <p className="quiet">Start a call in the simulator to see its path.</p>}</section>
    </>
  );
}
