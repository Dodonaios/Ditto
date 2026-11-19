// Side by side: the same message to a twin and the baseline (the same LLM, told only the
// name), or to two twins. What the footprint adds shows at a glance. Two LLM calls.
import { useEffect, useState } from "react";

import {
  CHAT_SOURCES,
  type CompareResponse,
  type ProfileCard,
  type TwinInfo,
  getJson,
  postJson,
  profileName,
} from "./api";

const REASONS: Record<string, string> = {
  no_llm_key: "Η σύγκριση χρειάζεται κλειδί LLM στο .env.",
  no_persona: "Αυτό το twin δεν έχει ακόμα Persona Model.",
  same_twin: "Διάλεξε δύο διαφορετικά twins, ή ένα twin και το baseline.",
  llm_error: "Το LLM δεν απάντησε. Δοκίμασε ξανά.",
  empty_message: "Γράψε πρώτα κάτι.",
};

export function Compare({ cards }: { cards: ProfileCard[] }) {
  const ready = cards.filter((card) => card.progress.persona);
  const [left, setLeft] = useState(ready[0]?.id ?? "");
  const [right, setRight] = useState("baseline");
  // Who writes the message: someone the twin knows (against the baseline), or "" for a stranger.
  const [interlocutor, setInterlocutor] = useState("");
  const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
  const [mode, setMode] = useState<"decision" | "chat">("decision");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CompareResponse | null>(null);
  // What was asked, and by whom: shown at the top of each side, as in a chat.
  const [asked, setAsked] = useState<{ message: string; writer: string | null } | null>(null);

  const againstBaseline = right === "baseline";

  // The people the first twin talks with in chats, to choose who is writing.
  useEffect(() => {
    if (!left) return;
    let current = true;
    getJson<TwinInfo>(`/api/twin?profile=${encodeURIComponent(left)}`)
      .then((info) => {
        if (!current) return;
        const found = info.available
          ? info.interlocutors.filter((person) => person.sources.some((source) => CHAT_SOURCES.includes(source)))
          : [];
        setPeople(found);
        setInterlocutor(found[0]?.id ?? "");
      })
      .catch(() => current && setPeople([]));
    return () => {
      current = false;
    };
  }, [left]);

  function chooseLeft(next: string) {
    setLeft(next);
    // A twin is never compared with itself: the other side goes back to the baseline.
    if (next === right) setRight("baseline");
    setResult(null);
  }

  const nameOf = (id: string) => {
    const card = cards.find((item) => item.id === id);
    return card ? profileName(card) : id;
  };

  async function run() {
    if (!message.trim() || busy) return;
    setBusy(true);
    setResult(null);
    setAsked({
      message: message.trim(),
      writer: againstBaseline && interlocutor ? (people.find((p) => p.id === interlocutor)?.name ?? null) : null,
    });
    try {
      setResult(
        await postJson<CompareResponse>("/api/compare", {
          message,
          mode,
          left,
          right: right === left ? "baseline" : right,
          interlocutor: againstBaseline && interlocutor ? interlocutor : null,
        }),
      );
    } catch {
      setResult({ available: false, reason: "llm_error" });
    } finally {
      setBusy(false);
    }
  }

  if (ready.length === 0) {
    return (
      <section>
        <h2>Σύγκριση</h2>
        <p className="notice">Χρειάζεται τουλάχιστον ένα twin με Persona Model.</p>
      </section>
    );
  }
  const writer = people.find((person) => person.id === interlocutor)?.name;
  return (
    <section>
      <h2>Σύγκριση</h2>
      <p className="hint">
        Το ίδιο μήνυμα, δύο απαντήσεις δίπλα-δίπλα. Το baseline είναι το ίδιο LLM που ξέρει μόνο το όνομα: η διαφορά του
        από το twin είναι ό,τι έμαθε από το footprint. Δύο κλήσεις στο LLM, περίπου 0,3 cent.
      </p>
      <div className="card compare-form">
        <label>
          <select value={left} onChange={(event) => chooseLeft(event.target.value)} aria-label="Πρώτο twin">
            {ready.map((card) => (
              <option key={card.id} value={card.id}>
                {profileName(card)}
              </option>
            ))}
          </select>
        </label>
        <span className="hint" style={{ margin: 0 }}>
          απέναντι σε
        </span>
        <label>
          <select
            value={right}
            onChange={(event) => {
              setRight(event.target.value);
              setResult(null);
            }}
            aria-label="Με τι συγκρίνεται"
          >
            <option value="baseline">Baseline (μόνο το όνομα)</option>
            {ready
              .filter((card) => card.id !== left)
              .map((card) => (
                <option key={card.id} value={card.id}>
                  {profileName(card)}
                </option>
              ))}
          </select>
        </label>
        <div className="mode" role="group" aria-label="Λειτουργία">
          <button className={mode === "decision" ? "active" : ""} onClick={() => setMode("decision")}>
            Απόφαση
          </button>
          <button className={mode === "chat" ? "active" : ""} onClick={() => setMode("chat")}>
            Chat
          </button>
        </div>
        {againstBaseline ? (
          <label className="compare-writer">
            <span className="hint" style={{ margin: 0 }}>
              γράφει
            </span>
            <select
              value={interlocutor}
              onChange={(event) => setInterlocutor(event.target.value)}
              aria-label="Ποιος γράφει το μήνυμα"
            >
              {people.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
              <option value="">κάποιος άγνωστος</option>
            </select>
          </label>
        ) : (
          <span className="hint" style={{ margin: 0 }}>
            Δύο twins δεν έχουν κοινούς ανθρώπους: και τα δύο απαντούν σε κάποιον άγνωστο.
          </span>
        )}
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            void run();
          }}
        >
          <input
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder={mode === "decision" ? "Π.χ. να δεχτώ δουλειά σε άλλη πόλη;" : "Μήνυμα"}
            aria-label="Μήνυμα"
          />
          <button className="send" disabled={busy || !message.trim()}>
            {busy ? "Σκέφτονται…" : "Σύγκρινε"}
          </button>
        </form>
      </div>

      {result && !result.available && <p className="notice">{REASONS[result.reason] ?? "Κάτι πήγε στραβά."}</p>}
      {result && result.available && (
        <>
          {againstBaseline && (
            <p className="hint">
              {writer
                ? `Γράφει ο/η ${writer}: το twin ξέρει ποιος είναι, το baseline όχι.`
                : "Γράφει κάποιος άγνωστος."}
            </p>
          )}
          <div className="compare-grid">
            {result.answers.map((side, index) => {
              const base = side.who === "baseline";
              const card = base ? undefined : cards.find((item) => item.id === side.who);
              const name = base ? "Baseline" : nameOf(side.who);
              return (
                <article
                  key={`${index}-${side.who}`}
                  className={`card compare-side ${base ? "is-base" : "is-twin"}`}
                  aria-label={name}
                >
                  <header className="compare-head">
                    {card?.portrait ? (
                      <img className="compare-avatar" src={card.portrait} alt="" />
                    ) : (
                      <span className="compare-avatar" aria-hidden="true">
                        {base ? "LLM" : name.slice(0, 1)}
                      </span>
                    )}
                    <div>
                      <div className="compare-name">{name}</div>
                      <div className="compare-kind">
                        {base ? `το ίδιο LLM, ξέρει μόνο το όνομα «${side.name}»` : "twin · Persona Model, μνήμη, ύφος"}
                      </div>
                    </div>
                  </header>
                  <div className="compare-chat">
                    {asked && (
                      <p className="compare-asked">
                        <span>{asked.writer ?? "Κάποιος άγνωστος"}</span>
                        {asked.message}
                      </p>
                    )}
                    {side.messages.map((text, line) => (
                      <p key={line} className="compare-line">
                        {text}
                      </p>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
