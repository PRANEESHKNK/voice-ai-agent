import { useCallback, useState, type FormEvent } from "react";
import { api, type Answer } from "../api";
import { Loading, PageHead, Problem, useData, words } from "../shared";

const TRY = ["What are your working hours?", "How much will my washing machine repair cost?", "How much is drain pump cleaning?", "क्या मरम्मत पर वारंटी मिलती है?"];

export function Knowledge() {
  const { data, error } = useData(useCallback(() => api.knowledge(), []));
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<Answer | null>(null);
  const [problem, setProblem] = useState("");
  const ask = async (text: string) => { setQuestion(text); try { setResult(await api.ask(text)); setProblem(""); } catch (e) { setProblem((e as Error).message); } };
  const submit = (e: FormEvent) => { e.preventDefault(); if (question.trim().length > 1) void ask(question.trim()); };
  if (!data) return error ? <Problem text={error} /> : <Loading />;
  return (
    <>
      <PageHead title="Knowledge base" intro="The agent answers only from these entries. If the answer is not here, a person takes over." />
      <section className="panel ask">
        <h2>Test a question</h2>
        <form onSubmit={submit}><input value={question} maxLength={300} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask in English or Hindi" aria-label="Question" /><button className="button">Ask</button></form>
        <div className="examples">{TRY.map((t) => <button key={t} onClick={() => ask(t)}>{t}</button>)}</div>
        <Problem text={problem} />
        {result && <div className="columns">
          <div className={`answer ${result.answered ? "good" : "bad"}`}><strong>{result.answered ? "Answered" : "Not in the knowledge base"}</strong>
            <p>{result.answered ? result.answer : "On a call, the agent would say that it has no confirmed answer and pass the case to staff."}</p>{result.answered && <small>Source: {result.sources.join(", ")}</small>}</div>
          <div><table><thead><tr><th>Retrieved document</th><th>File</th><th>Similarity</th></tr></thead>
            <tbody>{result.retrieved.map((r) => <tr key={r.id}><td><strong>{r.id}</strong><small>{r.title}</small></td><td>{r.file}</td><td>{r.score.toFixed(2)}</td></tr>)}</tbody></table></div>
        </div>}
      </section>
      <div className="columns wide-left">
        <section className="panel"><h2>Questions and answers</h2><div className="faq">{data.faq.map((f) => <details key={f.id}><summary>{f.question}<small>{f.id}, {words(f.topic).toLowerCase()}</small></summary><p>{f.answer}</p><p lang="hi">{f.answer_hi}</p></details>)}</div></section>
        <section className="panel"><h2>Sample prices</h2><table><thead><tr><th>Repair</th><th>Price</th></tr></thead><tbody>{data.prices.map((p) => <tr key={p.id}><td><strong>{p.service}</strong><small>{p.id}, {p.appliance === "any" ? "all appliances" : p.appliance}</small></td><td className="nowrap">{p.price.replaceAll("Rs ", "₹")}</td></tr>)}</tbody></table></section>
      </div>
      <p className="quiet">Embeddings: {data.embeddings}. Vector search: FAISS.</p>
    </>
  );
}
