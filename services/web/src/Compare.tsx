// Side by side: the same message to a twin and the baseline (the same LLM, told only the
// name), or to two twins. What the footprint adds shows at a glance. Two LLM calls.
import { useState } from "react";

import { type CompareResponse, type ProfileCard, postJson, profileName } from "./api";

const REASONS: Record<string, string> = {
  no_llm_key: "Η σύγκριση χρειάζεται κλειδί LLM στο .env.",
  no_persona: "Αυτό το twin δεν έχει ακόμα Persona Model.",
  llm_error: "Το LLM δεν απάντησε. Δοκίμασε ξανά.",
  empty_message: "Γράψε πρώτα κάτι.",
};

export function Compare({ cards }: { cards: ProfileCard[] }) {
  const ready = cards.filter((card) => card.progress.persona);
  const [left, setLeft] = useState(ready[0]?.id ?? "");
  const [right, setRight] = useState("baseline");
  const [mode, setMode] = useState<"decision" | "chat">("decision");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CompareResponse | null>(null);

  const nameOf = (id: string) => {
    const card = cards.find((item) => item.id === id);
    return card ? profileName(card) : id;
  };

  async function run() {
    if (!message.trim() || busy) return;
    setBusy(true);
    setResult(null);
    try {
      setResult(
        await postJson<CompareResponse>("/api/compare", {
          message,
          mode,
          left,
          right,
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
  return (
    <section>
      <h2>Σύγκριση</h2>
      <p className="hint">
        Το ίδιο μήνυμα, δύο απαντήσεις δίπλα-δίπλα. Το baseline είναι το ίδιο LLM που ξέρει μόνο το όνομα: η διαφορά του
        από το twin είναι ό,τι έμαθε από το footprint. Δύο κλήσεις στο LLM, περίπου 0,3 cent.
      </p>
      <div className="card compare-form">
        <label>
          <select value={left} onChange={(event) => setLeft(event.target.value)} aria-label="Πρώτο twin">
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
          <select value={right} onChange={(event) => setRight(event.target.value)} aria-label="Με τι συγκρίνεται">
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
        <div className="compare-grid">
          {result.answers.map((side) => {
            const base = side.who === "baseline";
            return (
              <div key={side.who} className={`card compare-side ${base ? "base" : "twin"}`}>
                <div className="why-label">
                  {base ? `Baseline · ξέρει μόνο το «${side.name}»` : `${nameOf(side.who)} · twin`}
                </div>
                {side.messages.map((text, index) => (
                  <p key={index} className="compare-line">
                    {text}
                  </p>
                ))}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
