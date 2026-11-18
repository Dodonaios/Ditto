import { useEffect, useState } from "react";

import {
  type Certainty,
  type Excerpt,
  type PersonaItem,
  type PersonaResponse,
  type PsychometricsResponse,
  SECTION_LABELS,
  SOURCE_LABELS,
  type SectionKey,
  clearCache,
  getCached,
  getJson,
  postJson,
} from "./api";
import { BookIcon, ForkIcon, HeartIcon, PenIcon } from "./Icons";
import { Loading } from "./Loading";

const SECTIONS: { key: SectionKey; hint: string; icon: typeof BookIcon }[] = [
  { key: "knowledge", hint: "Τι ξέρει και τι ισχύει για τη ζωή του.", icon: BookIcon },
  { key: "style", hint: "Πώς γράφει, σε κάθε άνθρωπο χωριστά.", icon: PenIcon },
  { key: "preferences", hint: "Τι του αρέσει, τι αποφεύγει, τι θεωρεί σημαντικό.", icon: HeartIcon },
  { key: "decision_patterns", hint: "Πώς αποφασίζει, και σε τι είδους περιστάσεις.", icon: ForkIcon },
];

const AUDIENCES: Record<string, string> = {
  everyone: "σε όλους",
  emails: "στα emails",
  notes: "στις σημειώσεις",
};

// "chat · Μυρτώ Σαρρή": where one piece of evidence comes from, in a few words.
function chip(excerpt: Excerpt): string {
  const source = SOURCE_LABELS[excerpt.source] ?? excerpt.source;
  return `${source} · ${excerpt.title ?? excerpt.author ?? excerpt.timestamp.slice(0, 10)}`;
}

function Evidence({ excerpts }: { excerpts: Excerpt[] }) {
  if (excerpts.length === 0) return null;
  const labels = [...new Set(excerpts.map(chip))];
  return (
    <>
      <div className="chips">
        {labels.slice(0, 3).map((label) => (
          <span className="chip" key={label}>
            {label}
          </span>
        ))}
        {labels.length > 3 && <span className="stat-label">+{labels.length - 3}</span>}
      </div>
      <details className="evidence">
        <summary>Τα μηνύματα που το δείχνουν ({excerpts.length})</summary>
        {excerpts.map((excerpt) => (
          <div className="excerpt" key={excerpt.id}>
            <div className="excerpt-meta">
              {SOURCE_LABELS[excerpt.source] ?? excerpt.source}
              {excerpt.title ? ` · ${excerpt.title}` : ""} · {excerpt.timestamp.slice(0, 10)} · {excerpt.author ?? "—"}
            </div>
            <span className={`bubble ${excerpt.is_subject ? "subject" : "other"}`}>{excerpt.text}</span>
          </div>
        ))}
      </details>
    </>
  );
}

// The analysis marks what the person does again and again in a reply with "Move:".
const MOVE = /^move:\s*/i;

function ItemCard({ item }: { item: PersonaItem }) {
  const label = item.topic ?? (item.audience ? (AUDIENCES[item.audience] ?? `προς ${item.audience}`) : null);
  const habits = (item.markers ?? []).filter((marker) => !MOVE.test(marker));
  const moves = (item.markers ?? []).filter((marker) => MOVE.test(marker)).map((marker) => marker.replace(MOVE, ""));
  return (
    <div className="card">
      {label && <span className={`tag ${item.audience ? "accent" : ""}`}>{label}</span>}
      <p className="item-title" style={{ marginTop: label ? 10 : 0 }}>
        {item.pattern ?? item.statement ?? item.summary}
      </p>
      {item.when && <p className="item-sub">Πότε: {item.when}</p>}
      {habits.length > 0 && (
        <ul className="markers">
          {habits.map((marker) => (
            <li key={marker}>{marker}</li>
          ))}
        </ul>
      )}
      {moves.length > 0 && (
        <>
          <div className="why-label">Τι κάνει συνήθως όταν απαντά</div>
          <ul className="markers">
            {moves.map((move) => (
              <li key={move}>{move}</li>
            ))}
          </ul>
        </>
      )}
      <Evidence excerpts={item.evidence} />
    </div>
  );
}

const TRAITS: Record<string, { name: string; hint: string }> = {
  openness: { name: "Ανοιχτότητα", hint: "περιέργεια, νέες ιδέες και εμπειρίες" },
  conscientiousness: { name: "Ευσυνειδησία", hint: "οργάνωση, συνέπεια, προγραμματισμός" },
  extraversion: { name: "Εξωστρέφεια", hint: "ενέργεια από τους άλλους, κοινωνικότητα" },
  agreeableness: { name: "Προσήνεια", hint: "συνεργασία, ευγένεια, εμπιστοσύνη" },
  neuroticism: { name: "Νευρωτισμός", hint: "πόσο εύκολα αναστατώνεται ή αγχώνεται" },
};
const LEVELS: Record<string, string> = { low: "Χαμηλή", medium: "Μέτρια", high: "Υψηλή", unknown: "Άγνωστο" };
const CERTAINTY: Record<Certainty, string> = { low: "χαμηλή", medium: "μέτρια", high: "υψηλή" };
const SITUATIONS: Record<string, string> = {
  someone_is_late: "Όταν κάποιος αργεί ή δεν τηρεί ό,τι συμφωνήθηκε",
  criticised: "Όταν δέχεται κριτική ή κατηγορία",
  asked_a_favour: "Όταν κάποιος ζητά χάρη ή χρήματα",
  under_pressure: "Όταν πιέζεται ή δεν έχει χρόνο",
  someone_upset: "Όταν κάποιος κοντινός είναι στεναχωρημένος",
  disagrees: "Όταν διαφωνεί με κάποιον",
};

type BuildStatus = { running: boolean; steps: { name: string; state: string; error: string | null }[] };

// The psychometric profile: estimates from the messages, never a diagnosis, never given to the twin.
function Psychometrics() {
  const [profile, setProfile] = useState<PsychometricsResponse | null>(null);
  const [usd, setUsd] = useState<number | null>(null);
  const [building, setBuilding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const load = () =>
    getCached<PsychometricsResponse>("/api/psychometrics")
      .then(setProfile)
      .catch(() => setProfile({ available: false }));
  useEffect(() => {
    void load();
    getJson<{ psychometrics?: { usd: number | null } }>("/api/build/estimate")
      .then((found) => setUsd(found.psychometrics?.usd ?? null))
      .catch(() => undefined);
  }, []);

  const build = async () => {
    setProblem(null);
    setBuilding(true);
    try {
      await postJson("/api/build/psychometrics", {});
      for (;;) {
        await new Promise((done) => window.setTimeout(done, 1500));
        const status = await getJson<BuildStatus>("/api/build/status");
        if (status.running) continue;
        const step = status.steps.find((item) => item.name === "psychometrics");
        if (step?.state !== "done") setProblem(step?.error ?? "Δεν ολοκληρώθηκε.");
        break;
      }
      clearCache();
      await load();
    } catch (error) {
      setProblem(
        error instanceof Error && error.message === "409"
          ? "Δεν ξεκίνησε: λείπει το κλειδί LLM ή τρέχει ήδη ένα χτίσιμο."
          : "Δεν ξεκίνησε: δεν απαντά ο builder.",
      );
    } finally {
      setBuilding(false);
    }
  };

  if (profile === null) return <Loading />;
  const note = (
    <p className="hint">
      Εκτιμήσεις από τα μηνύματα, για να τις διαβάζεις: ένα σύντομο Big Five και τι κάνει σε μερικές συνηθισμένες
      περιστάσεις. Δεν είναι ψυχολογικό τεστ ούτε διάγνωση. Το twin δεν τις βλέπει και δεν μπαίνουν στην εκπαίδευση, για
      να μη γίνει μια ετικέτα ο τρόπος που φέρεται.
    </p>
  );
  if (!profile.available) {
    return (
      <>
        {note}
        <div className="card run-panel">
          <p className="hint">Δεν έχει φτιαχτεί ακόμα για αυτό το twin.</p>
          <div className="run-actions">
            <button className="send" disabled={building} onClick={() => void build()}>
              {building
                ? "Φτιάχνεται…"
                : `Φτιάξ' το${usd !== null ? ` (≈ ${usd < 0.01 ? "< 0,01" : usd.toFixed(2).replace(".", ",")} $)` : ""}`}
            </button>
          </div>
          {problem && <p className="notice">{problem}</p>}
        </div>
      </>
    );
  }
  return (
    <>
      {note}
      <h3>Big Five</h3>
      <div className="cards">
        {profile.traits.map((row) => (
          <div className="card" key={row.trait}>
            <span className="tag accent">{TRAITS[row.trait]?.name ?? row.trait}</span>
            <p className="item-sub" style={{ marginTop: 6 }}>
              {TRAITS[row.trait]?.hint}
            </p>
            <div className={`trait-level ${row.level}`}>
              {(["low", "medium", "high"] as const).map((level) => (
                <i key={level} className={row.level === level ? "on" : ""} />
              ))}
              <span>{LEVELS[row.level]}</span>
            </div>
            {row.level === "unknown" ? (
              <p className="item-sub">Δεν φαίνεται στα μηνύματα.</p>
            ) : (
              <>
                <p className="item-title">{row.statement}</p>
                <p className="item-sub">Βεβαιότητα: {CERTAINTY[row.certainty]}</p>
              </>
            )}
            <Evidence excerpts={row.evidence} />
          </div>
        ))}
      </div>
      <h3>Τι κάνει όταν…</h3>
      <div className="cards">
        {profile.situations.map((row) => (
          <div className="card" key={row.situation}>
            <span className="tag">{SITUATIONS[row.situation] ?? row.situation}</span>
            {row.answer ? (
              <>
                <p className="item-title" style={{ marginTop: 10 }}>
                  {row.answer}
                </p>
                <p className="item-sub">Βεβαιότητα: {CERTAINTY[row.certainty]}</p>
              </>
            ) : (
              <p className="item-sub" style={{ marginTop: 10 }}>
                Άγνωστο: δεν φαίνεται στα μηνύματα.
              </p>
            )}
            <Evidence excerpts={row.evidence} />
          </div>
        ))}
      </div>
    </>
  );
}

// Step 2: the Persona Model, open for inspection. Every claim shows the messages behind it.
export function Persona() {
  const [persona, setPersona] = useState<PersonaResponse | null>(null);
  const [section, setSection] = useState<SectionKey | "psychometrics">("knowledge");

  useEffect(() => {
    getCached<PersonaResponse>("/api/persona")
      .then(setPersona)
      .catch(() => setPersona({ available: false }));
  }, []);

  if (persona === null) return <Loading lines={5} />;
  if (!persona.available) {
    return (
      <>
        <h2>Persona Model</h2>
        <p className="notice">Δεν υπάρχει ακόμα. Χτίσ' το από το βήμα 0, με κλειδί LLM.</p>
      </>
    );
  }

  const current = SECTIONS.find((item) => item.key === section);
  return (
    <>
      <h2>Τι έμαθε για τον άνθρωπο</h2>
      <p className="hint">
        Από {persona.messages_analyzed} μηνύματα, μόνο από το κομμάτι εκμάθησης, με το {persona.generated_by}. Κάθε
        εύρημα δείχνει τα μηνύματα που το στηρίζουν· ό,τι δεν έχει απόδειξη πετιέται.
      </p>
      <div className="tabs">
        {SECTIONS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.key}
              className={`tab ${section === item.key ? "active" : ""}`}
              onClick={() => setSection(item.key)}
            >
              <Icon size={16} />
              {SECTION_LABELS[item.key]}
              <span className="count">{persona.sections[item.key].length}</span>
            </button>
          );
        })}
        <button
          className={`tab ${section === "psychometrics" ? "active" : ""}`}
          onClick={() => setSection("psychometrics")}
        >
          Ψυχομετρικό προφίλ
        </button>
      </div>
      {current ? (
        <>
          <p className="hint">{current.hint}</p>
          <div className="cards">
            {persona.sections[current.key].map((item, index) => (
              <ItemCard key={`${current.key}-${index}`} item={item} />
            ))}
          </div>
        </>
      ) : (
        <Psychometrics />
      )}
    </>
  );
}
