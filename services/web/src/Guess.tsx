// "Ποιο είναι το αληθινό;": a moment from the replay test, the person's real reply and the
// twin's, in random order. Whoever plays guesses which one the person really wrote. The more
// often the twin is taken for the person, the closer it is. Uses the report already made: no
// LLM call, and nothing is kept.
import { useMemo, useState } from "react";

const ROUNDS = 10;

type Turn = { author: string; is_subject: boolean; messages: string[] };
export type GuessRow = { id: string; context: Turn[]; reference: string[]; answers: Record<string, string[]> };

type Round = { row: GuessRow; twin: string[]; realFirst: boolean };

function shuffled<T>(items: T[]): T[] {
  const out = [...items];
  for (let index = out.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [out[index], out[other]] = [out[other], out[index]];
  }
  return out;
}

function deal(rows: GuessRow[], engine: string): Round[] {
  const playable = rows.filter(
    (row) => row.context.length > 0 && row.reference.length > 0 && (row.answers[engine]?.length ?? 0) > 0,
  );
  return shuffled(playable)
    .slice(0, ROUNDS)
    .map((row) => ({ row, twin: row.answers[engine], realFirst: Math.random() < 0.5 }));
}

function Reply({ messages }: { messages: string[] }) {
  return (
    <>
      {messages.map((message, index) => (
        <div key={index} style={{ marginBottom: 3 }}>
          <span className="bubble subject">{message}</span>
        </div>
      ))}
    </>
  );
}

export function Guess({ rows, subject, engine }: { rows: GuessRow[]; subject: string; engine: string }) {
  const [game, setGame] = useState(0); // a new deal on every "play again"
  const rounds = useMemo(() => deal(rows, engine), [rows, engine, game]);
  const [playing, setPlaying] = useState(false);
  const [at, setAt] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const [right, setRight] = useState(0);

  if (rounds.length < 3) return null; // too few moments to make a game of it

  const start = () => {
    setGame((count) => count + 1);
    setAt(0);
    setPicked(null);
    setRight(0);
    setPlaying(true);
  };

  if (!playing) {
    return (
      <div className="card guess">
        <h3>Ποιο είναι το αληθινό;</h3>
        <p className="hint">
          Μια στιγμή από μια πραγματική συζήτηση, και δύο απαντήσεις: αυτή που έγραψε πραγματικά ο/η {subject} και αυτή
          του twin. Μάντεψε ποια είναι η αληθινή, σε {rounds.length} γύρους. Όσο πιο συχνά σε ξεγελάει το twin, τόσο πιο
          πιστό είναι.
        </p>
        <button className="send" onClick={start}>
          Παίξε
        </button>
      </div>
    );
  }

  if (at >= rounds.length) {
    const fooled = rounds.length - right;
    return (
      <div className="card guess">
        <h3>Ποιο είναι το αληθινό;</h3>
        <p className="guess-score">
          Βρήκες την αληθινή σε {right} από {rounds.length}. Το twin σε ξεγέλασε {fooled}{" "}
          {fooled === 1 ? "φορά" : "φορές"}.
        </p>
        <p className="hint">
          Αν δεν ξεχώριζε καθόλου από τον άνθρωπο, θα έβρισκες περίπου τη μισή φορά, όσο και στην τύχη. Όσο πιο κοντά
          στο {Math.round(rounds.length / 2)} από {rounds.length}, τόσο πιο πιστό το twin.
        </p>
        <button className="ghost" onClick={start}>
          Ξαναπαίξε
        </button>
      </div>
    );
  }

  const round = rounds[at];
  const options = round.realFirst ? [round.row.reference, round.twin] : [round.twin, round.row.reference];
  const real = round.realFirst ? 0 : 1;
  const choose = (index: number) => {
    if (picked !== null) return;
    setPicked(index);
    if (index === real) setRight((count) => count + 1);
  };
  return (
    <div className="card guess">
      <div className="guess-head">
        <h3>Ποιο είναι το αληθινό;</h3>
        <span className="tag">
          γύρος {at + 1} από {rounds.length}
        </span>
      </div>
      <div className="guess-context">
        {round.row.context.slice(-3).map((turn, index) => (
          <div className="memory-line" key={index}>
            <span className="memory-author">{turn.is_subject ? subject : turn.author}: </span>
            {turn.messages.join(" / ")}
          </div>
        ))}
      </div>
      <p className="hint" style={{ margin: "10px 0" }}>
        Ποια απάντηση έγραψε πραγματικά ο/η {subject};
      </p>
      <div className="guess-options">
        {options.map((messages, index) => {
          const state = picked === null ? "" : index === real ? "real" : "twin";
          return (
            <button
              key={index}
              className={`guess-option ${state} ${picked === index ? "picked" : ""}`}
              onClick={() => choose(index)}
              disabled={picked !== null}
            >
              <span className="tag">
                {picked === null ? (index === 0 ? "Α" : "Β") : index === real ? "αληθινή" : "twin"}
              </span>
              <Reply messages={messages} />
            </button>
          );
        })}
      </div>
      {picked !== null && (
        <div className="guess-next">
          <span className={picked === real ? "guess-right" : "guess-wrong"}>
            {picked === real ? "Σωστά." : "Σε ξεγέλασε το twin."}
          </span>
          <button
            className="send"
            onClick={() => {
              setAt((index) => index + 1);
              setPicked(null);
            }}
          >
            {at + 1 < rounds.length ? "Επόμενο" : "Αποτέλεσμα"}
          </button>
        </div>
      )}
    </div>
  );
}
