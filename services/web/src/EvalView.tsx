import { useEffect, useState } from "react";

import { getJson } from "./api";

type Measures = Record<string, number>;
type Row = {
  id: string;
  kind: string;
  with: string[];
  context: { author: string; is_subject: boolean; messages: string[] }[];
  reference: string[];
  answers: Record<string, string[]>;
  verdicts?: Record<string, string>;
};
type EvalResponse =
  | { available: false }
  | {
      available: true;
      subject: string;
      cases: number;
      engines: Record<string, { measures: Measures; failed: number }>;
      judge: null | {
        by: string;
        pairs: Record<string, Record<string, number>>;
        engines: Record<string, { meaning: number | null; style: number | null; wins: number }>;
      };
      rows: Row[];
    };

const ENGINE_LABELS: Record<string, string> = {
  twin: "Twin (Persona Model + μνήμη)",
  baseline: "Baseline (μόνο το όνομα)",
  lora: "LoRA (Krikri)",
  both: "LoRA + LLM (το LoRA προτείνει, το LLM διαλέγει)",
};

const MEASURE_LABELS: Record<string, string> = {
  script: "Ίδια γραφή",
  bursts: "Πλήθος μηνυμάτων",
  length: "Μήκος",
  surface: "Κεφαλαία και στίξη",
  words: "Ίδιες λέξεις",
};

const percent = (value: number | undefined) => (value === undefined ? "—" : `${Math.round(value * 100)}%`);

function Bubbles({ messages, subject }: { messages: string[]; subject: boolean }) {
  if (messages.length === 0) return <span className="tag">καμία απάντηση</span>;
  return (
    <>
      {messages.map((message, index) => (
        <div key={index} style={{ marginBottom: 3 }}>
          <span className={`bubble ${subject ? "subject" : "copy"}`}>{message}</span>
        </div>
      ))}
    </>
  );
}

const SHORT_NAMES: Record<string, string> = {
  twin: "Twin",
  baseline: "Baseline",
  lora: "LoRA",
  both: "LoRA + LLM",
};

// One engine's score on one measure, as a bar out of 100%.
function Bar({ engine, value, label }: { engine: string; value: number | undefined; label: string }) {
  const width = value === undefined ? 0 : Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className="bar-row">
      <span>{SHORT_NAMES[engine] ?? engine}</span>
      <div className="bar-track">
        <div className={`bar-fill ${engine}`} style={{ width: `${width}%` }} />
      </div>
      <span className="bar-value">{label}</span>
    </div>
  );
}

// Step 4: how faithfully the twin answers, against replies it has never seen.
export function EvalView() {
  const [report, setReport] = useState<EvalResponse | null>(null);

  useEffect(() => {
    getJson<EvalResponse>("/api/eval")
      .then(setReport)
      .catch(() => setReport({ available: false }));
  }, []);

  if (report === null) return <p className="hint">Φόρτωση…</p>;
  if (!report.available) {
    return (
      <>
        <h2>Πόσο πιστό είναι το αντίγραφο</h2>
        <p className="notice">
          Δεν έχει τρέξει ακόμα το replay test. Τρέχει από τη γραμμή εντολών, με κλειδί LLM:{" "}
          <code>docker compose run --rm eval replay</code>
        </p>
      </>
    );
  }

  const engines = Object.keys(report.engines);
  const measures = Object.keys(report.engines[engines[0]]?.measures ?? {});
  return (
    <>
      <h2>Πόσο πιστό είναι το αντίγραφο</h2>
      <p className="hint">
        {report.cases} απαντήσεις του {report.subject} που κρατήθηκαν στην άκρη και δεν τις είδε ποτέ ούτε η
        ανάλυση ούτε η μνήμη. Κάθε μηχανή παίρνει τη συζήτηση μέχρι εκείνο το σημείο και απαντά. Το baseline
        είναι το ίδιο LLM που ξέρει μόνο το όνομα: η διαφορά του από το twin είναι ό,τι έμαθε από το footprint.
      </p>

      <div className="card" style={{ marginBottom: 16 }}>
        <h3>Πόσο μοιάζει η απάντηση με την πραγματική</h3>
        <div className="bars">
          {measures.map((measure) => (
            <div key={measure}>
              <div className="bar-group-name">{MEASURE_LABELS[measure] ?? measure}</div>
              {engines.map((name) => (
                <Bar
                  key={name}
                  engine={name}
                  value={report.engines[name].measures[measure]}
                  label={percent(report.engines[name].measures[measure])}
                />
              ))}
            </div>
          ))}
          {report.judge &&
            (["meaning", "style"] as const).map((aspect) => (
              <div key={aspect}>
                <div className="bar-group-name">
                  {aspect === "meaning" ? "Νόημα, κατά τον τυφλό κριτή (1–5)" : "Ύφος, κατά τον τυφλό κριτή (1–5)"}
                </div>
                {engines.map((name) => {
                  const score = report.judge!.engines[name]?.[aspect] ?? null;
                  return (
                    <Bar
                      key={name}
                      engine={name}
                      value={score === null ? undefined : score / 5}
                      label={score === null ? "—" : score.toFixed(1)}
                    />
                  );
                })}
              </div>
            ))}
        </div>
        {report.judge ? (
          <p className="hint" style={{ margin: "14px 0 0" }}>
            Τυφλός κριτής ({report.judge.by}): βλέπει την πραγματική απάντηση και δύο υποψήφιες, χωρίς να
            ξέρει ποια μηχανή έγραψε ποια.{" "}
            {Object.entries(report.judge.pairs).map(([pair, tally]) => (
              <span key={pair}>
                {pair}:{" "}
                {Object.entries(tally)
                  .filter(([key]) => key !== "failed")
                  .map(([key, value]) => `${key === "tie" ? "ισοπαλία" : key} ${value}`)
                  .join(", ")}
                .{" "}
              </span>
            ))}
          </p>
        ) : (
          <p className="hint" style={{ margin: "14px 0 0" }}>
            Οι μετρήσεις αυτές κοιτούν μόνο τη μορφή. Ο κριτής για το νόημα δεν έτρεξε.
          </p>
        )}
      </div>

      <h3>Δίπλα-δίπλα: η πραγματική απάντηση και τα αντίγραφα</h3>
      <div className="cards">
        {report.rows.slice(0, 12).map((row) => (
          <div className="card" key={row.id}>
            <span className="tag">με: {row.with.join(", ")}</span>
            <div style={{ margin: "8px 0" }}>
              {row.context.map((turn, index) => (
                <div className="memory-line" key={index}>
                  <span className="memory-author">{turn.author}: </span>
                  {turn.messages.join(" / ")}
                </div>
              ))}
            </div>
            <div className="why-label">Τι απάντησε πραγματικά</div>
            <Bubbles messages={row.reference} subject />
            {engines.map((name) => (
              <div key={name}>
                <div className="why-label">{ENGINE_LABELS[name] ?? name}</div>
                <Bubbles messages={row.answers[name] ?? []} subject={false} />
              </div>
            ))}
          </div>
        ))}
      </div>
    </>
  );
}
