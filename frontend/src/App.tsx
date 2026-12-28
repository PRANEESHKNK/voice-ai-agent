import { useCallback, useEffect, useState } from "react";
import { api, type Health } from "./api";
import { Dashboard } from "./pages/Dashboard";
import { Handoffs } from "./pages/Handoffs";
import { Knowledge } from "./pages/Knowledge";
import { Schedule } from "./pages/Schedule";
import { Simulator } from "./pages/Simulator";
import { Workflow } from "./pages/Workflow";

const PAGES = { dashboard: "Dashboard", simulator: "Call simulator", workflow: "Agent workflow", schedule: "Technician schedule", handoffs: "Human handoff", knowledge: "Knowledge base" };
type Page = keyof typeof PAGES;
const fromHash = (): Page => { const h = location.hash.slice(1); return h in PAGES ? (h as Page) : "dashboard"; };

function Service({ name, ok, note }: { name: string; ok: boolean; note: string }) {
  return <li><span className={`dot ${ok ? "on" : ""}`} /><span>{name}</span><span className="note">{note}</span></li>;
}

export function App() {
  const [page, setPage] = useState<Page>(fromHash);
  const [callId, setCallId] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [version, setVersion] = useState(0); // a new value reloads the open page after a reset
  const [resetError, setResetError] = useState("");

  const checkHealth = useCallback(() => api.health().then(setHealth).catch(() => setHealth(null)), []);
  useEffect(() => {
    const onHash = () => { setPage(fromHash()); window.scrollTo(0, 0); };
    addEventListener("hashchange", onHash);
    void checkHealth();
    const timer = setInterval(checkHealth, 15000);
    return () => { removeEventListener("hashchange", onHash); clearInterval(timer); };
  }, [checkHealth]);

  const reset = async () => {
    if (!confirm("Delete all calls and bookings, and load the mock data again?")) return;
    try { await api.reset(); setCallId(null); setVersion((v) => v + 1); setResetError(""); } catch (e) { setResetError((e as Error).message); }
  };

  return (
    <div className="shell">
      <aside>
        <a className="brand" href="#dashboard">Repair Desk<small>Voice AI agent</small></a>
        <nav aria-label="Main">
          {Object.entries(PAGES).map(([key, label]) => <a key={key} href={`#${key}`} aria-current={page === key ? "page" : undefined}>{label}</a>)}
        </nav>
        <div className="services">
          <ul>
            <Service name="PostgreSQL" ok={!!health?.postgres} note={health?.postgres ? "connected" : "offline"} />
            <Service name="MongoDB" ok={!!health?.mongo} note={health?.mongo ? "connected" : "offline"} />
            <Service name="Language" ok={!!health && health.language_engine !== "offline-rules"} note={health?.language_engine.replace("-rules", " rules") ?? "unknown"} />
            <Service name="LangSmith" ok={!!health?.langsmith} note={health?.langsmith ? "tracing" : "off"} />
          </ul>
          <button className="plain" onClick={reset}>Reset demo data</button>
          {resetError && <p className="problem">{resetError}</p>}
        </div>
      </aside>
      <main key={version}>
        {page === "dashboard" && <Dashboard />}
        {page === "simulator" && <Simulator callId={callId} onCall={setCallId} />}
        {page === "workflow" && <Workflow callId={callId} onCall={setCallId} />}
        {page === "schedule" && <Schedule />}
        {page === "handoffs" && <Handoffs />}
        {page === "knowledge" && <Knowledge />}
      </main>
    </div>
  );
}
