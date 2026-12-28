import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Call, type Customer, type Reply } from "../api";
import { Loading, PageHead, Problem, Tag, useData, visitState, words } from "../shared";

const EXAMPLES = ["My washing machine is not draining", "मशीन में पानी नहीं निकल रहा है", "Near the main temple, around 10 AM", "Come sometime after lunch, maybe",
  "Actually, I will not be home", "मशीन में से जलने की बदबू आ रही है", "How much will the repair cost?", "What are your working hours?", "Do not call me again"];

// Browser speech. Reading aloud works in most browsers, the microphone mainly in Chrome and Edge.
type Recognizer = { lang: string; start(): void; onresult: (e: { results: { transcript: string }[][] }) => void; onend: () => void; onerror: (e: { error: string }) => void };
const browser = window as unknown as Record<string, (new () => Recognizer) | undefined>;
const SpeechInput = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;

function speak(text: string, language: string | null) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const line = new SpeechSynthesisUtterance(text);
  line.lang = language === "Hindi" ? "hi-IN" : "en-IN";
  speechSynthesis.speak(line);
}

const blocked = (c: Customer) => (c.status === "cancelled" ? "Visit is cancelled" : c.status === "human_review" && !c.opted_out ? "Case is with staff" : "");

export function Simulator({ callId, onCall }: { callId: string | null; onCall: (id: string | null) => void }) {
  const { data: customers, error, reload } = useData(useCallback(() => api.customers(), []));
  const [selected, setSelected] = useState("");
  const [call, setCall] = useState<Call | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [sound, setSound] = useState(false);
  const [listening, setListening] = useState(false);
  const thread = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);

  // Open the last call again when you return to this page.
  useEffect(() => { if (callId && !call) api.call(callId).then((c) => { setCall(c); setSelected(c.customer_id); }).catch(() => onCall(null)); }, [callId, call, onCall]);
  useEffect(() => { thread.current?.scrollTo({ top: thread.current.scrollHeight }); }, [call]);

  const run = async (action: () => Promise<Call>) => {
    setBusy(true); setProblem("");
    try {
      const known = call?.messages.length ?? 0;
      const next = await action();
      setCall(next); onCall(next.call_id); setText("");
      if (sound) {
        const fresh = next.messages.slice(next.call_id === call?.call_id ? known : 0).filter((m) => m.role === "agent");
        speak(fresh.map((m) => m.text).join(" "), next.language);
      }
    } catch (e) { setProblem((e as Error).message); }
    setBusy(false); void reload(); box.current?.focus();
  };
  const send = (reply: Reply) => call && run(() => api.reply(call.call_id, reply));
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) void send({ type: "speech", value: text.trim() }); };
  const listen = () => {
    if (!SpeechInput) return;
    const input = new SpeechInput();
    input.lang = call?.language === "Hindi" ? "hi-IN" : "en-IN";
    input.onresult = (e) => setText(e.results[0][0].transcript);
    input.onend = () => setListening(false);
    input.onerror = (e) => { setListening(false); setProblem(`The microphone did not work (${e.error}). You can type the reply.`); };
    setListening(true); input.start();
  };

  if (!customers) return error ? <Problem text={error} /> : <Loading />;
  const live = call?.status === "waiting_for_customer";
  const person = customers.find((c) => c.id === (selected || call?.customer_id));
  const caller = customers.find((c) => c.id === call?.customer_id);

  return (
    <>
      <PageHead title="Call simulator" intro="You play the customer. Press a key, type in English or Hindi, or stay silent.">
        <label className="check"><input type="checkbox" checked={sound} onChange={(e) => { setSound(e.target.checked); if (!e.target.checked) speechSynthesis?.cancel(); }} />Read the agent aloud</label>
      </PageHead>
      <Problem text={problem} />
      <div className="simulator">
        <section className="panel people">
          <h2>Customer</h2>
          <ul>{customers.map((c) => { const s = visitState(c); return (
            <li key={c.id}><button aria-pressed={person?.id === c.id} onClick={() => setSelected(c.id)}>
              <span><strong>{c.name}</strong><small>{c.id}, {c.time_slot}, {c.language}</small></span><Tag tone={s.tone}>{s.label}</Tag></button></li>); })}</ul>
          <button className="button full" disabled={!person || busy || !!blocked(person)} onClick={() => person && run(() => api.startCall(person.id))}>
            {person ? blocked(person) || `Call ${person.name}` : "Choose a customer"}</button>
        </section>

        <section className="panel phone" aria-label="Conversation">
          <h2>{call ? <>{caller?.name ?? call.customer_id}<small>{live ? `On the line, attempt ${call.attempt}` : `Call ended: ${words(call.outcome ?? "").toLowerCase()}`}</small></> : "No call yet"}</h2>
          <div className="thread" ref={thread} aria-live="polite">
            {!call && <p className="quiet">Choose a customer on the left and start the call.</p>}
            {call && call.messages.length === 0 && <p className="quiet">The call was blocked before it started, because this customer asked not to be called.</p>}
            {call?.messages.map((m, i) => <div key={i} className={`line ${m.role}`}><span className="who">{m.role === "agent" ? "Agent" : "Customer"}</span>
              <p>{m.type === "keypress" ? `Pressed ${m.text}` : m.text}</p>{m.sources && <small>Source: {m.sources.join(", ")}</small>}</div>)}
          </div>
          <div className="controls">
            <div className="keys">{["1", "2", "3", "7"].map((k) => <button key={k} disabled={!live || busy} onClick={() => send({ type: "keypress", value: k })}>
              <b>{k}</b><small>{{ "1": "Confirm", "2": "Cancel", "3": "Reschedule", "7": "Wrong key" }[k]}</small></button>)}
              <button disabled={!live || busy} onClick={() => send({ type: "no_answer", value: "" })}><b>…</b><small>No answer</small></button></div>
            <form onSubmit={submit}>
              <input ref={box} value={text} onChange={(e) => setText(e.target.value)} disabled={!live} maxLength={500} placeholder={live ? "Say something in English or Hindi" : "Start a call first"} aria-label="What the customer says" />
              {SpeechInput && <button type="button" className="plain" disabled={!live || listening} onClick={listen}>{listening ? "Listening…" : "Speak"}</button>}
              <button className="button" disabled={!live || busy || !text.trim()}>Send</button>
            </form>
            <details><summary>Example replies</summary><div className="examples">{EXAMPLES.map((x) => <button key={x} disabled={!live} onClick={() => { setText(x); box.current?.focus(); }}>{x}</button>)}</div></details>
          </div>
        </section>

        <div className="stack">
          <section className="panel">
            <h2>Extracted JSON</h2>
            {call?.details ? <pre>{JSON.stringify(call.details, null, 2)}</pre> : <p className="quiet">Appears when the Detail Agent starts.</p>}
          </section>
          {call && call.decisions.length > 0 && <section className="panel"><h2>Decisions</h2>
            <ul className="log">{call.decisions.map((d, i) => <li key={i}><strong>{d.customer_id !== "-" && `${d.customer_id} `}{words(d.decision)}</strong><span>{d.reason}</span></li>)}</ul></section>}
          <section className="panel">
            <h2>Agent steps</h2>
            {call ? <><ol className="steps">{call.path.map((p, i) => <li key={i}><strong>{words(p.node)}</strong><span>{p.note}</span></li>)}</ol><a href="#workflow">See this call in the workflow</a></> : <p className="quiet">Each graph node appears here as it runs.</p>}
          </section>
        </div>
      </div>
    </>
  );
}
