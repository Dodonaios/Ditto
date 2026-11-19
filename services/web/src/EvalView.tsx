import { useCallback, useEffect, useState } from "react";

import { clearCache, getCached, getJson, postJson } from "./api";
import { Guess } from "./Guess";
import { Loading } from "./Loading";
import { Spend } from "./Spend";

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
      // Replies of an older test that were only a photo, a sticker or a voice message: left out.
      dropped?: number;
      engines: Record<string, { measures: Measures; failed: number }>;
      judge: null | {
        by: string;
        orders?: number;
        pairs: Record<string, Record<string, number>>;
        engines: Record<string, { meaning: number | null; style: number | null; wins: number }>;
        marks_include_dropped?: boolean;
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
  script: "Ίδια γραφή (ελληνικά ή greeklish)",
  bursts: "Πλήθος μηνυμάτων στη σειρά",
  length: "Μήκος",
  surface: "Κεφαλαία και στίξη",
  words: "Ίδιες λέξεις (όχι το νόημα)",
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

type Estimate =
  | { available: false; reason: string }
  | {
      available: true;
      profile: string;
      llm: boolean;
      can_run: boolean;
      split: boolean;
      cases: number;
      all_cases: number;
      engines: string[];
      calls: number;
      usd: number | null;
      minutes: number;
    };

type RunStatus = {
  running: boolean;
  profile: string | null;
  done: number;
  total: number;
  error: string | null;
  finished: string | null;
};

// How many replies a run tests. Quick: enough to see that it works, for a few cents.
// Normal: a sample spread over the people the person writes to, enough for the numbers to
// settle (the win rate within about ±4 points), in a fraction of the time and the cost.
// All: every reply kept aside.
const QUICK = 5;
const NORMAL = 150;
type Size = "quick" | "normal" | "all";
const LIMITS: Record<Size, number | null> = { quick: QUICK, normal: NORMAL, all: null };

const dollars = (usd: number) =>
  usd < 0.01
    ? "< 0,01 $"
    : `≈ ${usd.toLocaleString("el-GR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

// Runs the replay test from the page: what it would cost first, then a button, then progress.
// It runs in the twin API, in the background, so leaving the page does not stop it.
function RunPanel({ hasReport, onFinished }: { hasReport: boolean; onFinished: () => void }) {
  const [open, setOpen] = useState(!hasReport);
  const [judge, setJudge] = useState(true);
  const [size, setSize] = useState<Size>("normal");
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    getJson<RunStatus>("/api/eval/status")
      .then(setStatus)
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!open) return;
    const limit = LIMITS[size];
    const query = `judge=${judge}` + (limit ? `&limit=${limit}` : "");
    getJson<Estimate>(`/api/eval/estimate?${query}`)
      .then(setEstimate)
      .catch(() => setEstimate({ available: false, reason: "offline" }));
  }, [open, judge, size]);

  const running = status?.running ?? false;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      getJson<RunStatus>("/api/eval/status")
        .then((next) => {
          setStatus(next);
          if (!next.running) onFinished();
        })
        .catch(() => undefined);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [running, onFinished]);

  const start = async () => {
    setProblem(null);
    try {
      const body = await postJson<{ available: boolean; reason?: string } & RunStatus>("/api/eval/run", {
        judge,
        limit: LIMITS[size],
      });
      if (!body.available) {
        setProblem(body.reason === "no_llm_key" ? "Λείπει το κλειδί LLM." : "Δεν βρέθηκαν απαντήσεις για το τεστ.");
        return;
      }
      setStatus(body);
    } catch (error) {
      setProblem(
        error instanceof Error && error.message === "409"
          ? "Τρέχει ήδη ένα τεστ. Περίμενε να τελειώσει."
          : "Δεν ξεκίνησε: δεν απαντά το twin API.",
      );
      getJson<RunStatus>("/api/eval/status")
        .then(setStatus)
        .catch(() => undefined);
    }
  };

  if (running && status) {
    const mine = estimate?.available ? status.profile === estimate.profile : true;
    const share = status.total > 0 ? status.done / status.total : 0;
    return (
      <div className="card run-panel">
        <h3>{mine ? "Τρέχει το τεστ…" : "Τρέχει τεστ για άλλο twin"}</h3>
        <div className="mini-bar">
          <i style={{ width: `${Math.round(share * 100)}%` }} />
        </div>
        <p className="hint">
          {status.total > 0 ? `${status.done} από ${status.total} βήματα. ` : "Ξεκινά. "}
          Πρώτα απαντούν οι μηχανές, μετά κρίνει ο κριτής. Συνεχίζει στο παρασκήνιο ακόμα κι αν φύγεις από τη σελίδα.
        </p>
      </div>
    );
  }

  if (!open) {
    return (
      <div className="run-again">
        <button className="ghost" onClick={() => setOpen(true)}>
          Ξανατρέξε το τεστ
        </button>
        {status?.error && <span className="hint">Το τελευταίο τεστ σταμάτησε ({status.error}).</span>}
      </div>
    );
  }

  return (
    <div className="card run-panel">
      <h3>{hasReport ? "Ξανατρέξε το τεστ" : "Τρέξε το τεστ πιστότητας"}</h3>
      {estimate === null ? (
        <p className="hint">Υπολογισμός…</p>
      ) : !estimate.available ? (
        <p className="notice">
          {estimate.reason === "no_persona"
            ? "Πρώτα χρειάζεται το Persona Model (βήμα «Ανάλυση»)."
            : "Δεν απαντά το twin API."}
        </p>
      ) : (
        <>
          <div className="run-options">
            <div className="mode">
              <button className={judge ? "active" : ""} onClick={() => setJudge(true)}>
                Με τυφλό κριτή
              </button>
              <button className={judge ? "" : "active"} onClick={() => setJudge(false)}>
                Χωρίς κριτή
              </button>
            </div>
            {estimate.all_cases > QUICK && (
              <div className="mode">
                <button className={size === "quick" ? "active" : ""} onClick={() => setSize("quick")}>
                  Γρήγορο ({QUICK})
                </button>
                {estimate.all_cases > NORMAL && (
                  <button className={size === "normal" ? "active" : ""} onClick={() => setSize("normal")}>
                    Κανονικό ({NORMAL})
                  </button>
                )}
                <button
                  className={size === "all" || (size === "normal" && estimate.all_cases <= NORMAL) ? "active" : ""}
                  onClick={() => setSize("all")}
                >
                  Όλες ({estimate.all_cases})
                </button>
              </div>
            )}
          </div>
          <p className="hint">
            {estimate.cases} απαντήσεις · μηχανές:{" "}
            {estimate.engines.map((name) => SHORT_NAMES[name] ?? name).join(", ")} · {estimate.calls} κλήσεις στο LLM
            {estimate.usd !== null && <> · {dollars(estimate.usd)} (εκτίμηση προς τα πάνω)</>}
            {estimate.minutes > 0 && <> · περίπου {estimate.minutes} λεπτά</>}.
            {judge
              ? " Ο κριτής βαθμολογεί και το νόημα, όχι μόνο τη μορφή."
              : " Χωρίς κριτή μετριέται μόνο η μορφή (γραφή, μήκος, λέξεις)."}
            {!estimate.engines.includes("lora") &&
              " Το LoRA μπαίνει στη σύγκριση όταν τρέχει ο model server (TWIN_MODEL_ENDPOINT)."}
          </p>
          {!estimate.split && (
            <p className="notice">
              Δεν έχουν κρατηθεί απαντήσεις στην άκρη (το βήμα split), οπότε δεν υπάρχει με τι να συγκριθεί.
            </p>
          )}
          {!estimate.llm && <p className="notice">Χρειάζεται κλειδί LLM στο .env (LLM_API_KEY).</p>}
          <Spend refresh={status?.finished ? 1 : 0} />
          <div className="run-actions">
            <button className="send" disabled={!estimate.can_run} onClick={() => void start()}>
              Τρέξε το τεστ{estimate.usd !== null && ` (${dollars(estimate.usd)})`}
            </button>
            {hasReport && (
              <button className="ghost" onClick={() => setOpen(false)}>
                Άκυρο
              </button>
            )}
          </div>
        </>
      )}
      {status?.error && <p className="notice">Το τελευταίο τεστ σταμάτησε ({status.error}).</p>}
      {problem && <p className="notice">{problem}</p>}
    </div>
  );
}

// Step 4: how faithfully the twin answers, against replies it has never seen.
export function EvalView() {
  const [report, setReport] = useState<EvalResponse | null>(null);

  const load = useCallback(() => {
    getCached<EvalResponse>("/api/eval")
      .then(setReport)
      .catch(() => setReport({ available: false }));
  }, []);
  useEffect(load, [load]);
  // After a run: the report is new, so nothing kept from before.
  const reload = useCallback(() => {
    clearCache();
    load();
  }, [load]);

  if (report === null) return <Loading lines={5} />;
  if (!report.available) {
    return (
      <>
        <h2>Πόσο πιστό είναι το αντίγραφο</h2>
        <p className="hint">
          Το τεστ κρατά στην άκρη πραγματικές απαντήσεις, που δεν τις είδε ποτέ ούτε η ανάλυση ούτε η μνήμη, και βάζει
          το αντίγραφο να απαντήσει στη θέση τους. Μετά τις συγκρίνει με τις πραγματικές.
        </p>
        <RunPanel hasReport={false} onFinished={reload} />
      </>
    );
  }

  const engines = Object.keys(report.engines);
  const measures = Object.keys(report.engines[engines[0]]?.measures ?? {});
  return (
    <>
      <h2>Πόσο πιστό είναι το αντίγραφο</h2>
      <p className="hint">
        {report.cases} απαντήσεις του {report.subject} που κρατήθηκαν στην άκρη και δεν τις είδε ποτέ ούτε η ανάλυση
        ούτε η μνήμη. Κάθε μηχανή παίρνει τη συζήτηση μέχρι εκείνο το σημείο και απαντά. Το baseline είναι το ίδιο LLM
        που ξέρει μόνο το όνομα: η διαφορά του από το twin είναι ό,τι έμαθε από το footprint.
      </p>
      <RunPanel hasReport onFinished={reload} />

      <Guess
        rows={report.rows}
        subject={report.subject}
        engine={engines.includes("both") ? "both" : engines.includes("twin") ? "twin" : engines[0]}
      />

      <div className="card" style={{ marginBottom: 16 }}>
        <h3>Πόσο μοιάζει η απάντηση με την πραγματική</h3>
        <p className="hint" style={{ marginTop: 0 }}>
          Κάθε μέτρηση είναι 100% όταν η απάντηση είναι ίδια με την πραγματική σε αυτό, και είναι ο μέσος όρος όλων των
          απαντήσεων. Οι «ίδιες λέξεις» μετρούν μόνο λέξεις που επαναλαμβάνονται: μια απάντηση με το ίδιο νόημα σε άλλα
          λόγια παίρνει λίγο. Το νόημα το κρίνει ο κριτής, πιο κάτω.
        </p>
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
            Τυφλός κριτής ({report.judge.by}): βλέπει την πραγματική απάντηση και δύο υποψήφιες, χωρίς να ξέρει ποια
            μηχανή έγραψε ποια.
            {report.judge.orders === 2 &&
              " Κρίνει κάθε περίπτωση δύο φορές, με αντίστροφη σειρά, και νίκη μετράει μόνο όταν οι δύο κρίσεις δεν διαφωνούν."}{" "}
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
        {report.dropped ? (
          <p className="hint" style={{ margin: "10px 0 0" }}>
            Δεν μετράνε {report.dropped} απαντήσεις αυτού του τεστ που ήταν μόνο φωτογραφία, sticker ή φωνητικό χωρίς
            κείμενο: δεν έχουν λέξεις για να συγκριθούν.
            {report.judge?.marks_include_dropped &&
              " Οι βαθμοί 1–5 του κριτή είναι όπως βγήκαν μαζί τους. Ξανατρέξε το τεστ για καθαρούς βαθμούς."}
          </p>
        ) : null}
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
