import { useEffect, useRef, useState } from "react";

import {
  type ChatResponse,
  MESSAGE_BREAK,
  SECTION_LABELS,
  SOURCE_LABELS,
  type Turn,
  type TwinInfo,
  type Why,
  postJson,
} from "./api";
import { Face } from "./Face";

type Mode = "chat" | "decision";
type EngineKey = "llm" | "lora";

// One bubble on screen. A turn of the twin is several bubbles that share an answer number.
type Bubble = { role: "them" | "twin"; text: string; answer?: number };

const REASONS: Record<string, string> = {
  no_llm_key: "Το twin χρειάζεται κλειδί LLM για να απαντήσει: βάλε το LLM_API_KEY στο .env και ξανασήκωσε το project.",
  no_persona: "Δεν υπάρχει ακόμα Persona Model για να μιλήσει το twin.",
  llm_error: "Το LLM δεν απάντησε. Δοκίμασε ξανά.",
  no_model_server: "Δεν έχει οριστεί model server για το LoRA (TWIN_MODEL_ENDPOINT).",
  model_server_error: "Ο model server του LoRA δεν απάντησε.",
};

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function WhyPanel({ why }: { why: Why | null | undefined }) {
  if (why === null) {
    return (
      <aside className="why">
        <h3>Γιατί απάντησε έτσι</h3>
        <p className="why-item">
          Αυτή η απάντηση ήρθε από τη μηχανή LoRA: το Krikri, εκπαιδευμένο στους διαλόγους του. Δεν
          διαβάζει Persona Model ούτε αναμνήσεις· ό,τι ξέρει είναι στα βάρη του, άρα δεν υπάρχει κάτι να
          δείξει εδώ.
        </p>
      </aside>
    );
  }
  if (why === undefined) {
    return (
      <aside className="why">
        <h3>Γιατί απάντησε έτσι</h3>
        <p className="why-item">
          Μετά από κάθε απάντηση, εδώ φαίνεται τι τη διαμόρφωσε: ποια στοιχεία του Persona Model
          εφαρμόστηκαν και ποιες αναμνήσεις ανακλήθηκαν. Μέσα στη συζήτηση το twin δεν τα αναφέρει ποτέ.
        </p>
      </aside>
    );
  }
  const used = why.memories.filter((memory) => memory.used);
  const unused = why.memories.filter((memory) => !memory.used);
  return (
    <aside className="why">
      <h3>Γιατί απάντησε έτσι</h3>
      <div className="why-label">Από το Persona Model</div>
      {why.persona.length === 0 && <p className="why-item">Κανένα συγκεκριμένο στοιχείο.</p>}
      {why.persona.map((item) => (
        <p className="why-item" key={item.id}>
          <span className="tag accent">{SECTION_LABELS[item.section]}</span> {item.text}
        </p>
      ))}
      <div className="why-label">Αναμνήσεις που χρησιμοποίησε</div>
      {used.length === 0 && <p className="why-item">Καμία.</p>}
      {used.map((memory) => (
        <MemoryCard key={memory.id} memory={memory} />
      ))}
      {unused.length > 0 && (
        <details className="evidence">
          <summary>Ανακλήθηκαν αλλά δεν χρησιμοποιήθηκαν ({unused.length})</summary>
          <div style={{ marginTop: 8 }}>
            {unused.map((memory) => (
              <MemoryCard key={memory.id} memory={memory} />
            ))}
          </div>
        </details>
      )}
    </aside>
  );
}

function MemoryCard({ memory }: { memory: Why["memories"][number] }) {
  return (
    <div className={`memory ${memory.used ? "" : "unused"}`}>
      <span className="tag">
        {SOURCE_LABELS[memory.source] ?? memory.source}
        {memory.title ? ` · ${memory.title}` : ""} · {memory.date}
      </span>
      {memory.lines.map((line, index) => (
        <div className="memory-line" key={index}>
          <span className="memory-author">{line.author}: </span>
          {line.text.length > 260 ? `${line.text.slice(0, 260)}…` : line.text}
        </div>
      ))}
    </div>
  );
}

// Step 3: talk to the twin. It answers in bursts, as the person writes, and explains itself aside.
export function Twin({ info }: { info: TwinInfo }) {
  const [interlocutor, setInterlocutor] = useState<string>("");
  const [mode, setMode] = useState<Mode>("chat");
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [whys, setWhys] = useState<(Why | null)[]>([]);
  const [engine, setEngine] = useState<EngineKey>("llm");
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (info.available && info.interlocutors.length > 0 && interlocutor === "") {
      setInterlocutor(info.interlocutors[0].id);
    }
  }, [info, interlocutor]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [bubbles, busy]);

  if (!info.available) {
    return <p className="notice">{REASONS.no_persona} Τρέξε πρώτα τα βήματα ingest, split και analyze.</p>;
  }

  // The conversation as the API wants it: consecutive bubbles of one side are one turn.
  function turns(list: Bubble[]): Turn[] {
    const out: Turn[] = [];
    for (const bubble of list) {
      const last = out[out.length - 1];
      if (last && last.role === bubble.role) last.text += MESSAGE_BREAK + bubble.text;
      else out.push({ role: bubble.role, text: bubble.text });
    }
    return out;
  }

  async function send() {
    const message = draft.trim();
    if (!message || busy) return;
    const history = turns(bubbles);
    setBubbles((list) => [...list, { role: "them", text: message }]);
    setDraft("");
    setBusy(true);
    setProblem(null);
    try {
      const response = await postJson<ChatResponse>("/api/chat", {
        interlocutor: interlocutor || null,
        mode,
        engine,
        history,
        message,
      });
      if (!response.available) {
        setProblem(REASONS[response.reason] ?? "Κάτι πήγε στραβά.");
        return;
      }
      const answer = whys.length;
      setWhys((list) => [...list, response.why]);
      setSelected(answer);
      // The messages of a burst arrive one after the other, as when a person types them.
      // The face speaks for as long as they keep coming.
      setSpeaking(true);
      for (const text of response.messages) {
        await sleep(Math.min(1400, 350 + text.length * 22));
        setBubbles((list) => [...list, { role: "twin", text, answer }]);
      }
    } catch {
      setProblem(REASONS.llm_error);
    } finally {
      setSpeaking(false);
      setBusy(false);
    }
  }

  function reset(next: () => void) {
    next();
    setBubbles([]);
    setWhys([]);
    setSelected(null);
    setProblem(null);
  }

  const them = info.interlocutors.find((person) => person.id === interlocutor);
  const canSend = engine === "lora" ? info.lora !== null : info.can_answer;
  return (
    <>
      {!info.can_answer && engine === "llm" && <p className="notice">{REASONS.no_llm_key}</p>}
      <div className="twin">
        <section className="card chat">
          <div className="chat-head">
            <div className="avatar">{info.subject.name.slice(0, 1)}</div>
            <div className="chat-who">
              <div className="chat-name">{info.subject.name}</div>
              <div className="chat-as">
                μιλάς ως:{" "}
                <select
                  value={interlocutor}
                  onChange={(event) => reset(() => setInterlocutor(event.target.value))}
                  aria-label="Ποιος συνομιλητής είσαι"
                >
                  {info.interlocutors.map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.name}
                    </option>
                  ))}
                  <option value="">κάποιος άγνωστος</option>
                </select>
              </div>
            </div>
            {info.lora && (
              <div className="mode" role="group" aria-label="Μηχανή">
                <button className={engine === "llm" ? "active" : ""} onClick={() => setEngine("llm")}>
                  LLM
                </button>
                <button className={engine === "lora" ? "active" : ""} onClick={() => setEngine("lora")}>
                  LoRA
                </button>
              </div>
            )}
            <div className="mode" role="group" aria-label="Λειτουργία">
              <button className={mode === "chat" ? "active" : ""} onClick={() => setMode("chat")}>
                Chat
              </button>
              <button className={mode === "decision" ? "active" : ""} onClick={() => setMode("decision")}>
                Απόφαση
              </button>
            </div>
          </div>

          <div className="messages">
            {bubbles.length === 0 && (
              <p className="empty">
                {mode === "chat"
                  ? `Γράψε του όπως θα του έγραφε ${them ? them.name : "ένας άγνωστος"}.`
                  : "Δώσε του ένα δίλημμα και δες τι θα αποφάσιζε, και γιατί."}
              </p>
            )}
            {bubbles.map((bubble, index) => (
              <div
                key={index}
                className={`row ${bubble.role} ${
                  bubble.role === "twin" && bubble.answer === selected ? "selected" : ""
                }`}
              >
                <span
                  className={`bubble ${bubble.role === "twin" ? "subject" : "other"}`}
                  onClick={() => bubble.answer !== undefined && setSelected(bubble.answer)}
                >
                  {bubble.text}
                </span>
              </div>
            ))}
            {busy && <div className="typing">γράφει…</div>}
            {problem && <p className="notice">{problem}</p>}
            <div ref={end} />
          </div>

          <form
            className="composer"
            onSubmit={(event) => {
              event.preventDefault();
              void send();
            }}
          >
            <input
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={mode === "chat" ? "Μήνυμα" : "Π.χ. να δεχτώ δουλειά σε άλλη πόλη;"}
              disabled={!canSend}
              aria-label="Μήνυμα"
            />
            <button className="send" disabled={!canSend || busy || !draft.trim()}>
              Αποστολή
            </button>
          </form>
        </section>

        <div className="side">
          <Face speaking={speaking} />
          <WhyPanel why={selected === null ? undefined : whys[selected]} />
        </div>
      </div>
      <p className="hint" style={{ marginTop: 12 }}>
        Μνήμη: {info.memories} αναμνήσεις, αναζήτηση{" "}
        {info.search === "hybrid" ? "με νόημα και με λέξεις" : "με λέξεις"}.
        {info.engine ? ` Μηχανή: ${info.engine}.` : ""}
      </p>
    </>
  );
}
