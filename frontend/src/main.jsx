import React, {useEffect, useRef, useState} from "react"
import {createRoot} from "react-dom/client"
import {Sunrise, BookOpen, ArrowRight, Search, ArrowUpRight, ChevronRight,
        KeyRound, Users, Download, CreditCard, ShieldCheck, Code2, X, Loader} from "lucide-react"
import "./style.css"

const topics = [
  [KeyRound, "Passwords", "Reset links and account access", "bg-orange-50 text-orange-700"],
  [Users, "Team members", "Invitations and roles", "bg-blue-50 text-blue-700"],
  [Download, "Report exports", "CSV files and row limits", "bg-emerald-50 text-emerald-700"],
  [CreditCard, "Billing", "Invoices, renewals and refunds", "bg-purple-50 text-purple-700"],
  [ShieldCheck, "Single sign-on", "SAML and identity providers", "bg-amber-50 text-amber-700"],
  [Code2, "Developer API", "Access, pagination and limits", "bg-slate-100 text-slate-600"]
]
const examples = ["How do I reset my password?", "What is the CSV row limit?",
                  "Can I get an annual refund?", "Can I connect to Salesforce?"]

function Drawer({docs, selected, quote, open, close}) {
  const modal = useRef()
  useEffect(() => { modal.current.showModal() }, [])
  const pos = quote ? selected?.content.indexOf(quote) : -1
  return <dialog ref={modal} onClose={close} aria-label="Help articles">
    <div className="flex items-center justify-between border-b pb-5">
      <button onClick={() => open(null)}>All articles</button>
      <button aria-label="Close" onClick={() => modal.current.close()}><X/></button>
    </div>
    {selected ? <>
      <p className="eyebrow mt-8">{selected.doc_id}</p>
      <h2>{selected.title}</h2>
      <p className="leading-8">{pos >= 0 ? <>
        {selected.content.slice(0,pos)}<mark>{quote}</mark>
        {selected.content.slice(pos+quote.length)}
      </> : selected.content}</p>
    </> : docs.map(doc =>
      <button key={doc.doc_id} onClick={() => open(doc)}
              className="w-full justify-between border-b py-5">{doc.title}<ChevronRight size={18}/></button>)}
  </dialog>
}

function Result({result, open}) {
  const {source, answer, trace, cache, ms} = result
  return <section className={'response ' + (!source ? 'declined' : '')}>
    <div className="eyebrow">{source ? "From the docs" : "Not enough evidence"}</div>
    <p className="my-4 text-lg leading-8">{answer}</p>
    <button onClick={() => open(source)}><BookOpen size={18}/>
      {source ? source.doc_id + " · " + source.title : "Browse help articles"} <ArrowUpRight size={16}/>
    </button>
    <details className="mt-5 border-t pt-4 text-sm text-slate-600">
      <summary className="cursor-pointer">How this answer was found · {ms} ms</summary>
      <p className="mt-3">{result.mode === 'gemini' ? 'Hybrid search · Gemini embeddings · Gemini reranking and generation' : result.mode === 'full' ? "Hybrid search · BGE · Mistral" : "Demo · BM25 and word matching"} · Redis {cache}</p>
      {cache === 'hit' && <p>Reused an answer for this document version. No search ran.</p>}
      {trace.map((step,i) => <p key={i} className="mt-2">
        <b>{i ? 'Retry' : 'Search'}</b> “{step.query}” {step.rewrite_cache && <span>· Redis {step.rewrite_cache}</span>} · {step.passages.join(' / ') || 'No matches'}
      </p>)}
      {source && <p className="mt-2">Quoted passage · {source.id}</p>}
    </details>
  </section>
}

function App() {
  const [docs,setDocs] = useState([])
  const [mode,setMode] = useState("")
  const [question,setQuestion] = useState("")
  const [result,setResult] = useState(null)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const [drawer,setDrawer] = useState(null)
  useEffect(() => {
    Promise.all(["articles","health"].map(path => fetch("/api/"+path).then(r => r.json())))
      .then(([articles,health]) => {setDocs(articles); setMode(health.mode)})
      .catch(() => setError("Could not load the help center. Check the server and refresh."))
  }, [])

  async function ask(q) {
    if (busy || q.trim().length < 2) return
    setQuestion(q)
    setBusy(true)
    setError("")
    setResult(null)
    try {
      const response = await fetch("/api/ask", {method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({question:q.trim()})})
      if (!response.ok) throw new Error()
      setResult(await response.json())
    } catch {
      setError("Search is unavailable. Try again or browse the articles below.")
    } finally {
      setBusy(false)
    }
  }
  function open(doc,quote="") { setDrawer({doc,quote}) }
  return <>
    <header className="bg-white border-b">
      <nav className="flex items-center gap-4">
        <div className="flex items-center gap-1 text-xl tracking-tight">
          <Sunrise size={34} className="text-orange-600 mr-1"/><b>Solstice</b>
          <span className="hidden sm:inline">Learning</span>
        </div>
        <span className="hidden md:inline border-l pl-5 text-sm text-slate-600">Help Center</span>
        <button className="ml-auto" onClick={() => open(null)}><BookOpen size={19}/>Browse docs</button>
      </nav>
    </header>
    <main className="py-6 md:py-8">
      <section className="hero">
        <div className="eyebrow">Admin support</div>
        <h1>How can we help?</h1>
        <p className="text-slate-700">Ask a question and see the exact passage from our docs.</p>
        <form onSubmit={e => {e.preventDefault();ask(question)}} className="flex items-center bg-white p-2 pl-4 mt-7 gap-3 shadow-lg rounded-2xl">
          <Search className="hidden sm:block text-slate-500"/>
          <input required minLength="2" maxLength="300" autoComplete="off" aria-label="Question"
             placeholder="Ask about a feature…" className="min-w-0 flex-1 py-2"
             value={question} disabled={busy} onChange={e => {setQuestion(e.target.value);setResult(null)}}/>
          <button className="submit" disabled={busy}>{busy ? <Loader className="animate-spin"/> : <>Ask <ArrowRight size={19}/></>}</button>
        </form>
      </section>
      <div aria-live="polite">
        {busy && <p className="mt-5">Checking the help articles…</p>}
        {error && <p role="alert" className="mt-5 text-red-800">{error}</p>}
        {result && <Result result={result} open={src => open(docs.find(d => d.doc_id===src?.doc_id),result.answer)}/>}
      </div>
      <h2>Popular questions</h2>
      <div className="flex flex-wrap gap-2">
        {examples.map(q => <button className="chip" disabled={busy} key={q} onClick={() => ask(q)}>{q}<ArrowUpRight size={15}/></button>)}
      </div>
      <h2>Explore topics</h2>
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {docs.map((doc,i) => {
          const [Icon,title,info,color] = topics[i] || [BookOpen,doc.title,doc.doc_id,"bg-slate-100"]
          return <button key={doc.doc_id} className="topic" onClick={() => open(doc)}>
            <span className={"p-3 rounded-xl "+color}><Icon size={22}/></span>
            <span>{title}<small>{info}</small></span><ChevronRight size={17} className="ml-auto text-slate-400"/>
          </button>
        })}
      </div>
      <footer className="flex flex-wrap justify-between gap-3 mt-9 border-t pt-5 text-sm text-slate-600">
        <span>{mode === "gemini" ? "Hybrid search · Gemini" : mode === "full" ? "Hybrid search · Mistral 7B" : "Demo mode · Keyword search"}</span>
        <span>{docs.length} help articles · Please leave out personal details</span>
      </footer>
    </main>
    {drawer && <Drawer docs={docs} selected={drawer.doc} quote={drawer.quote} open={open} close={() => setDrawer(null)}/>}
  </>
}

createRoot(document.getElementById("root")).render(<App/>)
