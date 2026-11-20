import { useCallback, useEffect, useRef, useState } from "react";

import { getJson } from "./api";
import { Ditto } from "./Ditto";
import { EngineChoice } from "./EngineChoice";

// Step 0: build a twin from the page. Data → who consents → the steps → done.
// The same steps as the command line, run by the builder service; counts only come back.

type Screen = "data" | "people" | "build" | "done";

type BuildInfo = {
  mode: "demo" | "own" | "example";
  profile: string;
  storage: "volume" | "folder";
  can_upload: boolean;
  raw: Record<string, number>;
  consent_saved: boolean;
  built: boolean;
  llm: string | null;
  kinds: string[];
};

type Row = {
  source: string;
  alias: string;
  name: string;
  consent: boolean;
  me: boolean;
  messages: number;
  conversations: number;
};

type StepView = {
  name: string;
  label: string;
  state: "pending" | "running" | "done" | "failed" | "skipped";
  report: Record<string, any>;
  error: string | null;
  seconds: number | null;
  // Calls to the LLM done, out of how many: only the analysis reports it.
  progress: { done: number; total: number } | null;
};

type Status = { running: boolean; steps: StepView[] };

type Estimate = {
  messages: number;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  llm: string | null;
  usd: number | null;
};

type UploadResult = { name: string; ok: boolean; kind?: string; files?: number; dropped?: number; reason?: string };

const SCREENS: { key: Screen; label: string }[] = [
  { key: "data", label: "Δεδομένα" },
  { key: "people", label: "Συναίνεση" },
  { key: "build", label: "Χτίσιμο" },
  { key: "done", label: "Έτοιμο" },
];

const RAW_LABELS: Record<string, string> = {
  whatsapp: "WhatsApp",
  email: "Email",
  documents: "Έγγραφα",
  notes: "Σημειώσεις",
  instagram: "Instagram",
  facebook: "Facebook",
  messenger: "Messenger",
};

const KIND_LABELS: Record<string, string> = {
  auto: "Αυτόματα",
  whatsapp: "WhatsApp (.txt, .zip ή .rar)",
  email: "Email (.mbox ή Takeout .zip/.rar)",
  instagram: "Instagram (.zip ή .rar)",
  facebook: "Facebook (.zip ή .rar)",
  documents: "Έγγραφα",
  notes: "Σημειώσεις",
};

const STATE_MARKS: Record<StepView["state"], string> = {
  pending: "·",
  running: "…",
  done: "✓",
  failed: "✗",
  skipped: "–",
};

// What the builder says about a file it could not take, in plain words.
const UPLOAD_REASONS: Record<string, string> = {
  "unknown file type": "δεν αναγνωρίστηκε τι είδους αρχείο είναι",
  "this file does not fit that kind": "δεν ταιριάζει στο είδος που διάλεξες",
  "unsafe path": "το zip/rar έχει αρχεία με ύποπτες διαδρομές",
  "too many files in the zip": "το zip/rar έχει πάρα πολλά αρχεία",
  "the zip unpacks to too much data": "το zip/rar ανοίγει σε πάρα πολλά δεδομένα",
  "the rar needs a password": "το rar έχει κωδικό",
  "no tool to open rar files": "λείπει το εργαλείο που ανοίγει .rar (bsdtar, unrar ή 7z)",
  "the rar could not be read": "το rar δεν διαβάστηκε (χαλασμένο ή χωρισμένο σε κομμάτια)",
  "this is a 7z, not a zip":
    "είναι 7z, όχι zip: φτιάξ' το ξανά ως zip (δεξί κλικ → Αποστολή προς → Συμπιεσμένος φάκελος)",
  "not a valid zip": "δεν είναι έγκυρο zip: ίσως δεν είχε τελειώσει η συμπίεση, ή χάλασε",
};

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function errorOf(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return typeof body.detail === "string" ? body.detail : `Σφάλμα ${response.status}`;
  } catch {
    return `Σφάλμα ${response.status}`;
  }
}

// What a finished step found, in one line. Only counts, as the builder sends them.
function summary(step: StepView): string {
  const r = step.report;
  if (step.state === "failed") return step.error ?? "Απέτυχε.";
  if (step.state === "skipped") return step.error ?? "Παραλείφθηκε.";
  if (step.state !== "done") return "";
  switch (step.name) {
    case "ingest":
      return Object.entries(r)
        .filter(([, counts]) => counts.found)
        .map(([source, counts]) => {
          const refused = counts.rejected_no_consent ? `, ${counts.rejected_no_consent} χωρίς συναίνεση` : "";
          return `${RAW_LABELS[source === "document" ? "documents" : source === "note" ? "notes" : source] ?? source}: ${counts.kept ?? 0} από ${counts.found}${refused}`;
        })
        .join(" · ");
    case "split":
      return `${r.train} μηνύματα για μάθηση, ${r.held_out} στην άκρη για την αξιολόγηση`;
    case "dataset":
      return `${r.examples} παραδείγματα διαλόγου για το LoRA`;
    case "face":
      return r.portrait
        ? `Βρέθηκε σε ${r.subject_faces} από ${r.faces} πρόσωπα, σε ${r.photos} φωτογραφίες`
        : r.photos
          ? "Δεν βρέθηκε πρόσωπο στις φωτογραφίες"
          : "Δεν υπάρχουν φωτογραφίες";
    case "analyze":
      return `${r.knowledge} γνώσεις, ${r.style} προφίλ ύφους, ${r.preferences} προτιμήσεις, ${r.decision_patterns} μοτίβα αποφάσεων (${r.model})`;
    default:
      return "";
  }
}

function Steps({ status }: { status: Status | null }) {
  if (!status || status.steps.length === 0) return null;
  return (
    <ol className="job">
      {status.steps.map((step) => (
        <li key={step.name} className={`job-step ${step.state}`}>
          <span className="job-mark">{STATE_MARKS[step.state]}</span>
          <div>
            <div className="job-label">
              {step.label}
              {step.seconds !== null && <span className="job-time"> · {step.seconds} δλ.</span>}
            </div>
            {summary(step) && <div className="job-report">{summary(step)}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}

// How long one call to the LLM is taken to last until the first one has finished.
const FIRST_CALL_SECONDS = 90;

// The analysis as a bar: the real calls finished, out of all of them, and within the current
// call a guess from the time that creeps towards the next mark without reaching it.
function AnalysisProgress({ step }: { step: StepView | undefined }) {
  const [now, setNow] = useState(() => Date.now());
  // When the current call began, and how long a call takes as far as we know.
  const call = useRef({ done: -1, at: Date.now(), seconds: FIRST_CALL_SECONDS });
  const running = step?.state === "pending" || step?.state === "running";
  const done = step?.progress?.done ?? 0;
  const total = step?.progress?.total ?? 0;

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, [running]);

  // A call has finished: the next one is taken to last as long as the last ones did.
  useEffect(() => {
    const at = Date.now();
    const last = call.current;
    const seconds = last.done >= 0 && done > last.done ? (at - last.at) / 1000 / (done - last.done) : last.seconds;
    call.current = { done, at, seconds: Math.max(seconds, 1) };
  }, [done]);

  if (!step) return null;
  let fraction = 0;
  if (step.state === "done") fraction = 1;
  else if (total > 0) {
    const elapsed = Math.max(0, (now - call.current.at) / 1000);
    const within = running ? 0.95 * (1 - Math.exp(-elapsed / call.current.seconds)) : 0;
    fraction = Math.min(1, (done + within) / total);
  }
  const percent = Math.round(fraction * 100);
  const label =
    step.state === "done"
      ? "Ολοκληρώθηκε"
      : step.state === "failed"
        ? "Σταμάτησε"
        : total > 0
          ? `Κλήση ${Math.min(done + 1, total)} από ${total}`
          : "Ξεκινά…";
  return (
    <div className={`progress ${step.state}`}>
      <div
        className="progress-bar"
        role="progressbar"
        aria-label="Πρόοδος ανάλυσης"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div className="progress-fill" style={{ width: `${percent}%` }} />
      </div>
      <div className="progress-label">
        <span>{label}</span>
        <span>{percent}%</span>
      </div>
    </div>
  );
}

function DataScreen({
  info,
  onInfo,
  onForget,
  next,
}: {
  info: BuildInfo;
  onInfo: () => void;
  onForget: () => void;
  next: () => void;
}) {
  const [kind, setKind] = useState("auto");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<UploadResult[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  async function send(files: FileList | null) {
    if (!files || files.length === 0) return;
    const form = new FormData();
    form.append("kind", kind);
    for (const file of Array.from(files)) form.append("files", file);
    setBusy(true);
    setProblem(null);
    try {
      const response = await fetch("/api/build/upload", { method: "POST", body: form });
      if (!response.ok) {
        setProblem(await errorOf(response));
        return;
      }
      const body = await response.json();
      setResults((list) => [...body.results, ...list]);
      onInfo();
    } catch {
      setProblem("Το ανέβασμα απέτυχε.");
    } finally {
      setBusy(false);
      if (picker.current) picker.current.value = "";
    }
  }

  const sources = Object.entries(info.raw);
  return (
    <section className="card build-card">
      {info.mode === "demo" ? (
        <>
          <h3>Ο Άρης, από τα ωμά του δεδομένα</h3>
          <p className="hint">
            Αυτό είναι το συνθετικό παράδειγμα: τα exports ενός επινοημένου ανθρώπου, μέσα στο repo. Θα χτιστεί από την
            αρχή, με τα ίδια βήματα που θα έτρεχαν σε πραγματικά δεδομένα. Για το δικό σου twin, γύρνα στα «Twins» και
            πάτα «Νέο twin».
          </p>
        </>
      ) : (
        <>
          <h3>Ρίξε εδώ τα exports σου</h3>
          <p className="hint">
            Όλα μαζί, όπως τα κατέβασες: zip του WhatsApp, το .mbox του Gmail, το zip του Instagram ή του Facebook,
            έγγραφα και σημειώσεις. Το σύστημα αναγνωρίζει μόνο του τι είναι το καθένα. Από το Instagram και το Facebook
            κρατά τις φωτογραφίες και τα μηνύματά σου (DMs). Τα αιτήματα μηνυμάτων, οι φωτογραφίες μέσα στα μηνύματα και
            τα στοιχεία του λογαριασμού δεν γράφονται πουθενά.
          </p>
          <div
            className={`drop big ${over ? "over" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setOver(false);
              void send(event.dataTransfer.files);
            }}
            onClick={() => picker.current?.click()}
          >
            <div className="drop-title">{busy ? "Ανεβαίνει…" : "Σύρε εδώ αρχεία, zip ή rar"}</div>
            <div className="hint" style={{ margin: 0 }}>
              ή πάτα για να τα διαλέξεις
            </div>
            <input ref={picker} type="file" multiple hidden onChange={(event) => void send(event.target.files)} />
          </div>
          {problem && <p className="notice">{problem}</p>}
          {results.length > 0 && (
            <ul className="uploads">
              {results.map((result, index) => (
                <li key={index} className={result.ok ? "good" : "bad"}>
                  <span className="upload-mark">{result.ok ? "✓" : "✗"}</span>
                  <span className="upload-name">{result.name}</span>
                  <span className="upload-what">
                    {result.ok
                      ? `${RAW_LABELS[result.kind ?? ""] ?? result.kind} · ${result.files} ${result.files === 1 ? "αρχείο" : "αρχεία"}${result.dropped ? ` (${result.dropped} αγνοήθηκαν)` : ""}`
                      : (UPLOAD_REASONS[result.reason ?? ""] ?? result.reason)}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <PasteNote
            onSaved={(result) => {
              setResults((list) => [result, ...list]);
              onInfo();
            }}
          />
          <details className="advanced">
            <summary>Προχωρημένα: πες εσύ τι είναι τα αρχεία</summary>
            <label>
              Είδος:{" "}
              <select value={kind} onChange={(event) => setKind(event.target.value)}>
                {info.kinds.map((key) => (
                  <option key={key} value={key}>
                    {KIND_LABELS[key] ?? key}
                  </option>
                ))}
              </select>
            </label>
          </details>
          <p className="hint storage">
            {info.storage === "volume"
              ? "Μένουν σε αυτόν τον υπολογιστή, σε έναν χώρο του Docker εκτός repo (χωρίς κρυπτογράφηση), μέχρι να τα σβήσεις."
              : "Μένουν στον φάκελο DATA_DIR που όρισες στο .env, σε αυτόν τον υπολογιστή."}
          </p>
        </>
      )}
      <div className="raw-counts">
        {sources.length === 0 ? (
          <span className="hint">Δεν υπάρχουν ακόμα δεδομένα.</span>
        ) : (
          sources.map(([source, count]) => (
            <span key={source} className="tag">
              {RAW_LABELS[source] ?? source}: {count} αρχεία
            </span>
          ))
        )}
      </div>
      <div className="build-actions">
        <button className="send" disabled={sources.length === 0} onClick={next}>
          Συνέχεια
        </button>
        {info.mode === "own" && info.storage === "volume" && sources.length > 0 && (
          <button className="ghost danger" onClick={onForget}>
            Διαγραφή αυτού του twin
          </button>
        )}
      </div>
    </section>
  );
}

function PeopleScreen({ next }: { next: () => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getJson<{ rows: Row[]; errors: Record<string, string> }>("/api/build/people")
      .then((body) => {
        setRows(body.rows);
        setErrors(body.errors);
      })
      .catch(() => setProblem("Τα exports δεν διαβάστηκαν."));
  }, []);

  function change(index: number, patch: Partial<Row>) {
    setRows((list) => list && list.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }

  async function save() {
    if (!rows) return;
    setSaving(true);
    setProblem(null);
    try {
      const response = await fetch("/api/build/people", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rows }),
      });
      if (!response.ok) {
        setProblem(await errorOf(response));
        return;
      }
      next();
    } catch {
      setProblem("Η λίστα δεν αποθηκεύτηκε.");
    } finally {
      setSaving(false);
    }
  }

  if (!rows) return <p className="hint">{problem ?? "Διαβάζω τα exports…"}</p>;
  const sources = [...new Set(rows.map((row) => row.source))];
  return (
    <section className="card build-card">
      <h3>Ποιος είσαι, και ποιος έχει συναινέσει</h3>
      <p className="hint">
        Αυτά είναι όλα τα ονόματα και οι διευθύνσεις που βρέθηκαν στα exports. Μια συζήτηση μπαίνει μόνο αν έχουν
        συναινέσει όλοι όσοι συμμετέχουν σε αυτήν· οι υπόλοιπες δεν γράφονται πουθενά. Γράψε το ίδιο όνομα σε δύο
        γραμμές και είναι ο ίδιος άνθρωπος σε όλες τις πηγές.
      </p>
      {sources.map((source) => (
        <div key={source}>
          <div className="why-label">
            {RAW_LABELS[source] ?? source}
            {errors[source] ? ` · δεν διαβάστηκε όλο (${errors[source]})` : ""}
          </div>
          <table className="consent">
            <thead>
              <tr>
                <th>Στο export</th>
                <th>Μηνύματα</th>
                <th>Ποιος είναι</th>
                <th>Εσύ</th>
                <th>Συναινεί</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) =>
                row.source !== source ? null : (
                  <tr key={index} className={row.me ? "me" : ""}>
                    <td>{row.alias}</td>
                    <td>{row.messages}</td>
                    <td>
                      <input
                        value={row.name}
                        placeholder={row.alias}
                        onChange={(event) => change(index, { name: event.target.value })}
                        aria-label={`Ποιος είναι ο ${row.alias}`}
                      />
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={row.me}
                        onChange={(event) => change(index, { me: event.target.checked })}
                        aria-label="Αυτός είμαι εγώ"
                      />
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={row.me || row.consent}
                        disabled={row.me}
                        onChange={(event) => change(index, { consent: event.target.checked })}
                        aria-label="Έχει συναινέσει"
                      />
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      ))}
      {rows.length === 0 && <p className="hint">Δεν βρέθηκαν συνομιλητές (μόνο έγγραφα και σημειώσεις).</p>}
      {problem && <p className="notice">{problem}</p>}
      <div className="build-actions">
        <button className="send" disabled={saving} onClick={() => void save()}>
          Αποθήκευση και συνέχεια
        </button>
      </div>
    </section>
  );
}

function BuildScreen({ info, next }: { info: BuildInfo; next: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [analysis, setAnalysis] = useState<Status | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const follow = useCallback(async (set: (status: Status) => void) => {
    for (;;) {
      const current = await getJson<Status>("/api/build/status");
      set(current);
      if (!current.running) return current;
      await sleep(1000);
    }
  }, []);

  async function start(url: string, set: (status: Status) => void): Promise<Status | null> {
    setProblem(null);
    const response = await fetch(url, { method: "POST" });
    if (!response.ok) {
      setProblem(await errorOf(response));
      return null;
    }
    return follow(set);
  }

  async function buildFree() {
    setEstimate(null);
    setAnalysis(null);
    const done = await start("/api/build/run", setStatus);
    if (done && done.steps.every((step) => step.state !== "failed")) {
      try {
        setEstimate(await getJson<Estimate>("/api/build/estimate"));
      } catch {
        setProblem("Δεν υπολογίστηκε το κόστος της ανάλυσης.");
      }
    }
  }

  const freeDone = status !== null && !status.running && status.steps.every((s) => s.state !== "failed");
  const analysisDone = analysis !== null && !analysis.running && analysis.steps.every((s) => s.state === "done");
  const running = (status?.running ?? false) || (analysis?.running ?? false);
  return (
    <section className="card build-card">
      <h3>Χτίσιμο</h3>
      <p className="hint">
        Πρώτα τα δωρεάν βήματα, που τρέχουν σε αυτόν τον υπολογιστή. Μετά η ανάλυση, που καλεί το LLM: πριν ξεκινήσει
        βλέπεις πόσο θα κοστίσει. Η μνήμη του twin χτίζεται μόνη της όταν τελειώσουν.
      </p>
      <EngineChoice profile={info.profile} mode={info.mode} storage={info.storage} />
      <div className="build-actions">
        <button className="send" disabled={running} onClick={() => void buildFree()}>
          {status ? "Χτίσε ξανά" : "Χτίσε"}
        </button>
      </div>
      <Steps status={status} />

      {freeDone && estimate && (
        <div className="estimate">
          <div className="why-label">Ανάλυση: το Persona Model</div>
          {info.llm ? (
            <p>
              Θα στείλει περίπου {estimate.input_tokens.toLocaleString("el-GR")} tokens από {estimate.messages}{" "}
              μηνύματα, σε {estimate.calls} {estimate.calls === 1 ? "κλήση" : "κλήσεις"} στο <code>{info.llm}</code>.{" "}
              {estimate.usd !== null
                ? `Εκτίμηση: έως ~${estimate.usd.toFixed(3)} $, μαζί με τον χρόνο σκέψης του μοντέλου.`
                : "Το κόστος αυτού του μοντέλου δεν είναι γνωστό εδώ."}
            </p>
          ) : (
            <p>Χρειάζεται κλειδί LLM στο .env για την ανάλυση.</p>
          )}
          <button
            className="send"
            disabled={!info.llm || running || analysisDone}
            onClick={() => void start("/api/build/analyze", setAnalysis)}
          >
            {estimate.usd !== null ? `Ξεκίνα την ανάλυση (~${estimate.usd.toFixed(3)} $)` : "Ξεκίνα την ανάλυση"}
          </button>
          {analysis && <AnalysisProgress step={analysis.steps.find((step) => step.name === "analyze")} />}
          <Steps status={analysis} />
        </div>
      )}
      {problem && <p className="notice">{problem}</p>}
      <div className="build-actions">
        <button className="send" disabled={!analysisDone && !(freeDone && !info.llm)} onClick={next}>
          Συνέχεια
        </button>
      </div>
    </section>
  );
}

function DoneScreen({ onFinished }: { onFinished: (step: "persona" | "twin") => void }) {
  return (
    <section className="card build-card">
      <div className="ready">
        <Ditto size={110} mood="idle" />
        <div>
          <h3>Το twin είναι έτοιμο</h3>
          <p className="hint" style={{ margin: 0 }}>
            Όπως το Ditto, πήρε τη μορφή κάποιου άλλου: από εδώ και πέρα γράφει όπως εκείνος.
          </p>
        </div>
      </div>
      <div className="build-actions">
        <button className="send" onClick={() => onFinished("persona")}>
          Δες το Persona Model
        </button>
        <button className="send" onClick={() => onFinished("twin")}>
          Μίλα στο twin
        </button>
      </div>
    </section>
  );
}

// Text pasted on the page (notes, a bio, an email), kept as a note of the twin's own, as if a
// .txt had been uploaded. From the friend's UI idea of pasting text instead of a file.
function PasteNote({ onSaved }: { onSaved: (result: UploadResult) => void }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setProblem(null);
    try {
      const response = await fetch("/api/build/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, text }),
      });
      if (!response.ok) {
        setProblem("Δεν αποθηκεύτηκε.");
        return;
      }
      const body = await response.json();
      onSaved({ ...body.result, name: body.result.name });
      setTitle("");
      setText("");
      setOpen(false);
    } catch {
      setProblem("Δεν αποθηκεύτηκε.");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button className="link paste-open" onClick={() => setOpen(true)}>
        ή επικόλλησε κείμενο: σημειώσεις, ένα βιογραφικό, ένα email
      </button>
    );
  }
  return (
    <div className="paste-note">
      <input
        value={title}
        maxLength={60}
        placeholder="Τίτλος (προαιρετικά)"
        onChange={(event) => setTitle(event.target.value)}
        aria-label="Τίτλος της σημείωσης"
      />
      <textarea
        autoFocus
        rows={6}
        value={text}
        placeholder="Επικόλλησε εδώ. Κρατιέται ως σημείωση δική σου, όπως ένα .txt."
        onChange={(event) => setText(event.target.value)}
        aria-label="Κείμενο της σημείωσης"
      />
      <div className="run-actions">
        <button className="send" disabled={busy || !text.trim()} onClick={() => void save()}>
          Κράτα τη σημείωση
        </button>
        <button className="ghost" onClick={() => setOpen(false)}>
          Άκυρο
        </button>
      </div>
      {problem && <p className="notice">{problem}</p>}
    </div>
  );
}

export function Build({
  onFinished,
  onChanged,
}: {
  onFinished: (step: "persona" | "twin") => void;
  onChanged: () => void;
}) {
  const [screen, setScreen] = useState<Screen>("data");
  const [info, setInfo] = useState<BuildInfo | null>(null);
  const [problem, setProblem] = useState(false);

  const load = useCallback(() => {
    getJson<BuildInfo>("/api/build/info")
      .then(setInfo)
      .catch(() => setProblem(true));
  }, []);
  useEffect(load, [load]);

  // Everything of your own, gone: the exports, the consent list and all that was built from them.
  async function forget() {
    const sure = window.confirm(
      "Να σβηστεί αυτό το twin από αυτόν τον υπολογιστή; Τα exports, η λίστα συναίνεσης και ό,τι χτίστηκε από αυτά. Δεν αναιρείται.",
    );
    if (!sure) return;
    await fetch("/api/build/own/forget", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    });
    setScreen("data");
    load();
    onChanged();
  }

  if (problem) return <p className="notice">Η υπηρεσία χτισίματος (builder) δεν απαντά.</p>;
  if (!info) return <p className="hint">Φόρτωση…</p>;
  // A ready-made example twin from the repo: built already, with its Persona Model and test.
  if (info.mode === "example") {
    return (
      <section className="card build-card">
        <div className="ready">
          <Ditto size={90} mood="idle" />
          <div>
            <h3>Έτοιμο παράδειγμα</h3>
            <p className="hint" style={{ margin: 0 }}>
              Αυτό το twin έρχεται χτισμένο με το repo, από ένα επινοημένο footprint: chats, emails, έγγραφα και
              σημειώσεις. Δεν ξαναχτίζεται από εδώ. Δείτε τι έμαθε, μιλήστε του ή δείτε την πιστότητά του.
            </p>
          </div>
        </div>
        <div className="build-actions">
          <button className="send" onClick={() => onFinished("persona")}>
            Τι έμαθε
          </button>
          <button className="ghost" onClick={() => onFinished("twin")}>
            Μίλα
          </button>
        </div>
      </section>
    );
  }
  return (
    <>
      <nav className="build-nav">
        {SCREENS.map((item, index) => (
          <span key={item.key} className={`build-nav-item ${screen === item.key ? "active" : ""}`}>
            {index + 1}. {item.label}
          </span>
        ))}
      </nav>
      {screen === "data" && (
        <DataScreen info={info} onInfo={load} onForget={() => void forget()} next={() => setScreen("people")} />
      )}
      {screen === "people" && <PeopleScreen next={() => setScreen("build")} />}
      {screen === "build" && <BuildScreen info={info} next={() => setScreen("done")} />}
      {screen === "done" && <DoneScreen onFinished={onFinished} />}
    </>
  );
}
