import { useEffect, useRef, useState } from "react";

import {
  CHAT_SOURCES,
  type ChatResponse,
  type Interlocutor,
  MESSAGE_BREAK,
  SECTION_LABELS,
  SOURCE_LABELS,
  type Turn,
  type TwinInfo,
  type Why,
  type WriteResponse,
  maskStyle,
  postJson,
} from "./api";
import { Corrections } from "./Corrections";
import { Ditto } from "./Ditto";
import { Face } from "./Face";
import { PersonalityCard } from "./PersonalityCard";

type Mode = "chat" | "decision" | "write";
type Kind = "email" | "message" | "note";

// One piece the twin wrote, with the task it was given and the "why" it points to.
type Piece = {
  task: string;
  kind: Kind;
  to: string | null;
  subject: string;
  body: string;
  answer: number;
};

const KIND_LABELS: Record<Kind, string> = { email: "Email", message: "Μήνυμα", note: "Σημείωση" };
type EngineKey = "llm" | "lora" | "both";

// One bubble on screen. A turn of the twin is several bubbles that share an answer number.
type Bubble = { role: "them" | "twin"; text: string; answer?: number };

// What chat and decision each keep while the other one is on screen.
type Thread = { bubbles: Bubble[]; whys: (Why | null)[]; selected: number | null };

// Who can be picked: chat contacts in the chat, the decision and a message; email contacts
// only for an email.
function contactsFor(people: Interlocutor[], mode: Mode, kind: Kind): Interlocutor[] {
  const wanted = mode === "write" && kind === "email" ? ["email"] : CHAT_SOURCES;
  return people.filter((person) => person.sources.some((source) => wanted.includes(source)));
}

const REASONS: Record<string, string> = {
  no_llm_key: "Το twin χρειάζεται κλειδί LLM για να απαντήσει: βάλε το LLM_API_KEY στο .env και ξανασήκωσε το project.",
  no_persona: "Δεν υπάρχει ακόμα Persona Model για να μιλήσει το twin.",
  llm_error: "Το LLM δεν απάντησε. Δοκίμασε ξανά.",
  no_model_server: "Δεν έχει οριστεί model server για το LoRA (TWIN_MODEL_ENDPOINT).",
  model_server_error: "Ο model server του LoRA δεν απάντησε.",
};

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

// The "LoRA + LLM" engine: the answers the LoRA wrote, the one the LLM picked, and its reason.
function PickCard({ pick }: { pick: NonNullable<Why["pick"]> }) {
  return (
    <>
      <div className="why-label">Τι πρότεινε το LoRA, τι διάλεξε το LLM</div>
      {pick.reason && <p className="why-item">{pick.reason}</p>}
      <ol className="proposals">
        {pick.proposals.map((burst, index) => (
          <li key={index} className={index === pick.chosen ? "chosen" : ""}>
            {burst.map((message, line) => (
              <span key={line} className="proposal-line">
                {message}
              </span>
            ))}
            {index === pick.chosen && <span className="tag accent">διαλέχτηκε</span>}
          </li>
        ))}
      </ol>
    </>
  );
}

function WhyPanel({ why, title }: { why: Why | null | undefined; title: string }) {
  if (why === null) {
    return (
      <aside className="why">
        <h3>{title}</h3>
        <p className="why-item">
          Αυτή η απάντηση ήρθε από τη μηχανή LoRA: το Krikri, εκπαιδευμένο στους διαλόγους του. Δεν διαβάζει Persona
          Model ούτε αναμνήσεις· ό,τι ξέρει είναι στα βάρη του, άρα δεν υπάρχει κάτι να δείξει εδώ.
        </p>
      </aside>
    );
  }
  if (why === undefined) {
    return (
      <aside className="why">
        <h3>{title}</h3>
        <p className="why-item">
          Μετά από κάθε απάντηση, εδώ φαίνεται τι τη διαμόρφωσε: ποια στοιχεία του Persona Model εφαρμόστηκαν και ποιες
          αναμνήσεις ανακλήθηκαν. Μέσα στη συζήτηση το twin δεν τα αναφέρει ποτέ.
        </p>
      </aside>
    );
  }
  const used = why.memories.filter((memory) => memory.used);
  const unused = why.memories.filter((memory) => !memory.used);
  return (
    <aside className="why">
      <h3>{title}</h3>
      {why.pick && <PickCard pick={why.pick} />}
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

function PieceCard({
  piece,
  toName,
  selected,
  busy,
  onSelect,
  onAgain,
}: {
  piece: Piece;
  toName: string | null;
  selected: boolean;
  busy: boolean;
  onSelect: () => void;
  onAgain: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const text = piece.subject ? `Θέμα: ${piece.subject}\n\n${piece.body}` : piece.body;
  return (
    <>
      <div className="row them">
        <span className="bubble other">{piece.task}</span>
      </div>
      <article className={`piece ${selected ? "selected" : ""}`} onClick={onSelect}>
        <div className="piece-head">
          <span className="tag accent">{KIND_LABELS[piece.kind]}</span>
          {toName && <span className="piece-to">προς {toName}</span>}
        </div>
        {piece.subject && <div className="piece-subject">{piece.subject}</div>}
        <div className="piece-body">{piece.body}</div>
        <div className="piece-actions">
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              void navigator.clipboard?.writeText(text).then(() => setCopied(true));
            }}
          >
            {copied ? "Αντιγράφηκε" : "Αντιγραφή"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={(event) => {
              event.stopPropagation();
              onAgain();
            }}
          >
            Ξαναγράψε
          </button>
        </div>
      </article>
    </>
  );
}

// Step 3: talk to the twin. It answers in bursts, as the person writes, and explains itself aside.
export function Twin({ info, portrait, mask }: { info: TwinInfo; portrait: string | null; mask: string | null }) {
  // Who the twin is talking to: the first person it knows from a chat, to start with; "" is
  // someone unknown, a choice of its own that nothing replaces.
  const [interlocutor, setInterlocutor] = useState<string>(() =>
    info.available ? (contactsFor(info.interlocutors, "chat", "email")[0]?.id ?? "") : "",
  );
  const [mode, setMode] = useState<Mode>("chat");
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [whys, setWhys] = useState<(Why | null)[]>([]);
  // The conversation of chat or decision while the other one is on screen.
  const [shelved, setShelved] = useState<Partial<Record<Mode, Thread>>>({});
  // With a LoRA server and an LLM key, the twin answers with both: the LoRA proposes, the LLM picks.
  const [engine, setEngine] = useState<EngineKey>(() =>
    info.available && info.lora && info.can_answer ? "both" : "llm",
  );
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<Kind>("email");
  const [pieces, setPieces] = useState<Piece[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  // "Δεν θα το έλεγα έτσι": the answer being corrected, the text, and the answers corrected
  // already (by mode, since chat and decision number their answers each on their own).
  const [fixing, setFixing] = useState<number | null>(null);
  const [fixText, setFixText] = useState("");
  const [fixed, setFixed] = useState<Record<string, string[]>>({});
  const [fixProblem, setFixProblem] = useState<string | null>(null);
  const [fixCount, setFixCount] = useState(0);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [bubbles, busy]);

  if (!info.available) {
    return <p className="notice">{REASONS.no_persona} Χτίσ' το από το βήμα 0.</p>;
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

  // Write mode: one whole piece (email, message, note), as the person would write it.
  async function writePiece(task: string, again?: Piece) {
    const pieceKind = again ? again.kind : kind;
    const to = again ? again.to : pieceKind === "note" ? null : interlocutor || null;
    setDraft("");
    setBusy(true);
    setProblem(null);
    try {
      const response = await postJson<WriteResponse>("/api/write", {
        recipient: to,
        kind: pieceKind,
        task,
      });
      if (!response.available) {
        setProblem(REASONS[response.reason] ?? "Κάτι πήγε στραβά.");
        return;
      }
      const answer = whys.length;
      setWhys((list) => [...list, response.why]);
      setSelected(answer);
      setPieces((list) => [
        ...list,
        { task, kind: pieceKind, to, subject: response.subject, body: response.body, answer },
      ]);
    } catch {
      setProblem(REASONS.llm_error);
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const message = draft.trim();
    if (!message || busy) return;
    if (mode === "write") {
      await writePiece(message);
      return;
    }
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
      for (const text of response.messages) {
        await sleep(Math.min(1400, 350 + text.length * 22));
        setBubbles((list) => [...list, { role: "twin", text, answer }]);
      }
    } catch {
      setProblem(REASONS.llm_error);
    } finally {
      setBusy(false);
    }
  }

  // What one answer of the twin was answering: the turn of the other side just before it.
  function asked(answer: number): string {
    const first = bubbles.findIndex((bubble) => bubble.answer === answer);
    const before: string[] = [];
    for (let index = first - 1; index >= 0 && bubbles[index].role === "them"; index -= 1) {
      before.unshift(bubbles[index].text);
    }
    return before.join(MESSAGE_BREAK);
  }

  function startFix(answer: number) {
    setFixing(answer);
    setFixProblem(null);
    setFixText(
      bubbles
        .filter((bubble) => bubble.answer === answer)
        .map((bubble) => bubble.text)
        .join("\n"),
    );
  }

  async function saveFix(answer: number) {
    const lines = fixText
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (lines.length === 0) return;
    const correction = {
      interlocutor: interlocutor || null,
      mode,
      message: asked(answer),
      answer: bubbles.filter((bubble) => bubble.answer === answer).map((bubble) => bubble.text),
      corrected: lines.join("\n"),
    };
    setFixProblem(null);
    // The twin API may be starting again (after an update, or while a large twin loads): a
    // save it does not answer is tried twice more, a few seconds apart, before giving up.
    for (let attempt = 0; ; attempt += 1) {
      try {
        const response = await postJson<{ available: boolean; reason?: string }>("/api/corrections", correction);
        if (!response.available) {
          setFixProblem(
            response.reason === "cannot_save"
              ? "Δεν αποθηκεύτηκε: το twin API δεν μπορεί να γράψει στον φάκελο της μνήμης του."
              : "Γράψε πρώτα πώς θα το έλεγε.",
          );
          return;
        }
        setFixed((all) => ({ ...all, [`${mode}:${answer}`]: lines }));
        setFixing(null);
        setFixCount((count) => count + 1);
        return;
      } catch (error) {
        const status = Number((error as Error).message);
        const unreachable = !status || status >= 500;
        if (unreachable && attempt < 2) {
          await sleep(2500);
          continue;
        }
        setFixProblem(
          unreachable
            ? "Δεν αποθηκεύτηκε: το twin API δεν απαντά αυτή τη στιγμή (μπορεί να ξεκινά). Το κείμενο μένει εδώ: πάτα ξανά σε λίγο."
            : `Δεν αποθηκεύτηκε: το twin API απάντησε με σφάλμα ${status}.`,
        );
        return;
      }
    }
  }

  function reset(next: () => void) {
    next();
    setFixing(null);
    setFixed({});
    setBubbles([]);
    setPieces([]);
    setWhys([]);
    setSelected(null);
    setProblem(null);
    setShelved({});
  }

  // The person chosen stays if they are in the list of what comes next; otherwise the first one
  // there. Someone unknown is in every list.
  function keepContact(nextMode: Mode, nextKind: Kind) {
    if (!info.available || interlocutor === "") return;
    const list = contactsFor(info.interlocutors, nextMode, nextKind);
    if (!list.some((person) => person.id === interlocutor)) setInterlocutor(list[0]?.id ?? "");
  }

  // Into or out of write mode the screen changes: start again. Chat and decision each keep
  // their own conversation, found again on coming back to it.
  function changeMode(next: Mode) {
    if (next === mode) return;
    if ((next === "write") !== (mode === "write")) {
      keepContact(next, kind);
      reset(() => setMode(next));
      return;
    }
    // While the twin is answering, its answer belongs to the conversation on screen.
    if (busy) return;
    const back = shelved[next];
    setShelved((all) => ({ ...all, [mode]: { bubbles, whys, selected } }));
    setBubbles(back?.bubbles ?? []);
    setWhys(back?.whys ?? []);
    setSelected(back?.selected ?? null);
    setProblem(null);
    setFixing(null);
    setMode(next);
  }

  const contacts = contactsFor(info.interlocutors, mode, kind);
  const them = info.interlocutors.find((person) => person.id === interlocutor);
  const nameOf = (id: string | null) =>
    info.interlocutors.find((person) => person.id === id)?.name ?? "κάποιον άγνωστο";
  const writing = mode === "write";
  const needsLlm = writing || engine !== "lora";
  const needsLora = !writing && engine !== "llm";
  const canSend = (!needsLlm || info.can_answer) && (!needsLora || info.lora !== null);
  return (
    <>
      {!info.can_answer && needsLlm && <p className="notice">{REASONS.no_llm_key}</p>}
      <div className="twin-page">
        <section className="card chat">
          <div className="chat-head">
            {portrait ? (
              <img className="avatar twin-face" src={portrait} alt="" style={maskStyle(mask)} />
            ) : (
              <div className="avatar twin-face">{info.subject.name.slice(0, 1)}</div>
            )}
            <div className="chat-who">
              <div className="chat-name">{info.subject.name}</div>
              <div className="chat-as">
                {writing ? "προς:" : "μιλάς ως:"}{" "}
                {writing && kind === "note" ? (
                  <span>τον εαυτό του</span>
                ) : (
                  <select
                    value={interlocutor}
                    onChange={(event) => reset(() => setInterlocutor(event.target.value))}
                    aria-label="Ποιος συνομιλητής είσαι"
                  >
                    {contacts.map((person) => (
                      <option key={person.id} value={person.id}>
                        {person.name}
                      </option>
                    ))}
                    <option value="">κάποιος άγνωστος</option>
                  </select>
                )}
              </div>
            </div>
            {info.lora && !writing && (
              <div className="mode" role="group" aria-label="Μηχανή">
                <button className={engine === "llm" ? "active" : ""} onClick={() => setEngine("llm")}>
                  LLM
                </button>
                <button className={engine === "lora" ? "active" : ""} onClick={() => setEngine("lora")}>
                  LoRA
                </button>
                <button
                  className={engine === "both" ? "active" : ""}
                  onClick={() => setEngine("both")}
                  title="Το LoRA γράφει τρεις απαντήσεις και το LLM διαλέγει αυτή που θα έστελνε ο άνθρωπος"
                >
                  LoRA + LLM
                </button>
              </div>
            )}
            <div className="mode" role="group" aria-label="Λειτουργία">
              <button
                className={mode === "chat" ? "active" : ""}
                disabled={busy && mode === "decision"}
                onClick={() => changeMode("chat")}
              >
                Chat
              </button>
              <button
                className={mode === "decision" ? "active" : ""}
                disabled={busy && mode === "chat"}
                onClick={() => changeMode("decision")}
              >
                Απόφαση
              </button>
              <button className={writing ? "active" : ""} onClick={() => changeMode("write")}>
                Γράψε
              </button>
            </div>
            {writing && (
              // A row of its own, so choosing a note (no recipient, a shorter line) moves nothing.
              <div className="kinds-row">
                <div className="mode" role="group" aria-label="Τι να γράψει">
                  {(Object.keys(KIND_LABELS) as Kind[]).map((key) => (
                    <button
                      key={key}
                      className={kind === key ? "active" : ""}
                      onClick={() => {
                        keepContact(mode, key);
                        setKind(key);
                      }}
                    >
                      {KIND_LABELS[key]}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="messages">
            {(writing ? pieces.length : bubbles.length) === 0 && (
              <p className="empty">
                {mode === "chat"
                  ? `Γράψε του όπως θα του έγραφε ${them ? them.name : "ένας άγνωστος"}.`
                  : mode === "decision"
                    ? "Δώσε του ένα δίλημμα και δες τι θα αποφάσιζε, και γιατί."
                    : "Πες του τι να γράψει. Γράφει όπως γράφει ο ίδιος αυτό το είδος κειμένου, σε αυτόν τον παραλήπτη. Μόνο με τη μηχανή LLM."}
              </p>
            )}
            {writing &&
              pieces.map((piece) => (
                <PieceCard
                  key={piece.answer}
                  piece={piece}
                  toName={piece.kind === "note" ? null : nameOf(piece.to)}
                  selected={piece.answer === selected}
                  busy={busy}
                  onSelect={() => setSelected(piece.answer)}
                  onAgain={() => void writePiece(piece.task, piece)}
                />
              ))}
            {!writing &&
              bubbles.map((bubble, index) => {
                // After the last message of an answer: "Δεν θα το έλεγα έτσι", or the correction.
                const answer = bubble.answer;
                const last =
                  bubble.role === "twin" &&
                  answer !== undefined &&
                  bubbles[index + 1]?.answer !== answer &&
                  !(busy && index === bubbles.length - 1);
                const done = answer !== undefined ? fixed[`${mode}:${answer}`] : undefined;
                return (
                  <div key={index} style={{ display: "contents" }}>
                    <div
                      className={`row ${bubble.role} ${
                        bubble.role === "twin" && bubble.answer === selected ? "selected" : ""
                      }`}
                    >
                      {bubble.role === "twin" && (
                        // The ditto mark opens each answer: what follows is the copy speaking.
                        <span className="mark" aria-hidden="true">
                          {bubbles[index - 1]?.answer !== bubble.answer ? "〃" : ""}
                        </span>
                      )}
                      <span
                        className={`bubble ${bubble.role === "twin" ? "subject" : "other"}`}
                        onClick={() => bubble.answer !== undefined && setSelected(bubble.answer)}
                      >
                        {bubble.text}
                      </span>
                    </div>
                    {last && answer !== undefined && fixing !== answer && (
                      <div className="fix-row">
                        {done ? (
                          <span className="fix-done">✓ Θα το λαμβάνει υπόψη: «{done.join(" / ")}»</span>
                        ) : (
                          <button className="link" onClick={() => startFix(answer)}>
                            Δεν θα το έλεγα έτσι
                          </button>
                        )}
                      </div>
                    )}
                    {last && answer !== undefined && fixing === answer && (
                      <form
                        className="fix-form"
                        onSubmit={(event) => {
                          event.preventDefault();
                          void saveFix(answer);
                        }}
                      >
                        <label className="hint" htmlFor={`fix-${answer}`} style={{ margin: 0 }}>
                          Πώς θα το έλεγε {info.subject.name}; Μία γραμμή για κάθε μήνυμα. Από εδώ και πέρα το twin θα
                          το βλέπει πρώτο, σε μηνύματα που μοιάζουν.
                        </label>
                        <textarea
                          id={`fix-${answer}`}
                          autoFocus
                          rows={3}
                          maxLength={2000}
                          value={fixText}
                          onChange={(event) => setFixText(event.target.value)}
                        />
                        <div className="run-actions">
                          <button className="send" disabled={!fixText.trim()}>
                            Κράτα τη διόρθωση
                          </button>
                          <button className="ghost" type="button" onClick={() => setFixing(null)}>
                            Άκυρο
                          </button>
                        </div>
                        {fixProblem && <p className="notice">{fixProblem}</p>}
                      </form>
                    )}
                  </div>
                );
              })}
            {busy && (
              <div className="typing">
                <Ditto size={34} mood="wobble" />
                {writing ? "γράφει…" : "πληκτρολογεί…"}
              </div>
            )}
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
              placeholder={
                mode === "chat"
                  ? "Μήνυμα"
                  : mode === "decision"
                    ? "Π.χ. να δεχτώ δουλειά σε άλλη πόλη;"
                    : "Π.χ. ότι θα λείπω την Παρασκευή"
              }
              disabled={!canSend}
              aria-label="Μήνυμα"
            />
            <button className="send" disabled={!canSend || busy || !draft.trim()}>
              Αποστολή
            </button>
          </form>
        </section>

        <div className="side">
          <Face />
          <WhyPanel
            why={selected === null ? undefined : whys[selected]}
            title={writing ? "Γιατί το έγραψε έτσι" : "Γιατί απάντησε έτσι"}
          />
          <Corrections refresh={fixCount} />
          <PersonalityCard />
        </div>
      </div>
    </>
  );
}
