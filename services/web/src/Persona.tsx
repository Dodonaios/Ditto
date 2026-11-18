import { useEffect, useState } from "react";

import {
  type Excerpt,
  type PersonaItem,
  type PersonaResponse,
  SECTION_LABELS,
  SOURCE_LABELS,
  type SectionKey,
  getJson,
} from "./api";
import { BookIcon, ForkIcon, HeartIcon, PenIcon } from "./Icons";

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

// Step 2: the Persona Model, open for inspection. Every claim shows the messages behind it.
export function Persona() {
  const [persona, setPersona] = useState<PersonaResponse | null>(null);
  const [section, setSection] = useState<SectionKey>("knowledge");

  useEffect(() => {
    getJson<PersonaResponse>("/api/persona")
      .then(setPersona)
      .catch(() => setPersona({ available: false }));
  }, []);

  if (persona === null) return <p className="hint">Φόρτωση του Persona Model…</p>;
  if (!persona.available) {
    return (
      <>
        <h2>Persona Model</h2>
        <p className="notice">Δεν υπάρχει ακόμα. Χτίσ' το από το βήμα 0, με κλειδί LLM.</p>
      </>
    );
  }

  const current = SECTIONS.find((item) => item.key === section)!;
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
      </div>
      <p className="hint">{current.hint}</p>
      <div className="cards">
        {persona.sections[section].map((item, index) => (
          <ItemCard key={`${section}-${index}`} item={item} />
        ))}
      </div>
    </>
  );
}
