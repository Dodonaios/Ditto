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

const SECTIONS: { key: SectionKey; hint: string }[] = [
  { key: "knowledge", hint: "Τι ξέρει και τι ισχύει για τη ζωή του" },
  { key: "style", hint: "Πώς γράφει, ανά συνομιλητή" },
  { key: "preferences", hint: "Τι του αρέσει, τι αποφεύγει, τι θεωρεί σημαντικό" },
  { key: "decision_patterns", hint: "Πώς αποφασίζει" },
];

function Evidence({ excerpts }: { excerpts: Excerpt[] }) {
  return (
    <details className="evidence">
      <summary>Από πού βγήκε ({excerpts.length})</summary>
      {excerpts.map((excerpt) => (
        <div className="excerpt" key={excerpt.id}>
          <div className="excerpt-meta">
            {SOURCE_LABELS[excerpt.source] ?? excerpt.source}
            {excerpt.title ? ` · ${excerpt.title}` : ""} · {excerpt.timestamp.slice(0, 10)} ·{" "}
            {excerpt.author ?? "—"}
          </div>
          <span className={`bubble ${excerpt.is_subject ? "subject" : "other"}`}>{excerpt.text}</span>
        </div>
      ))}
    </details>
  );
}

function ItemCard({ item }: { item: PersonaItem }) {
  return (
    <div className="card">
      {item.topic && <span className="tag">{item.topic}</span>}
      {item.audience && <span className="tag accent">{item.audience}</span>}
      <p className="item-title" style={{ marginTop: item.topic || item.audience ? 8 : 0 }}>
        {item.pattern ?? item.statement ?? item.summary}
      </p>
      {item.when && <p className="item-sub">Πότε: {item.when}</p>}
      {item.markers && item.markers.length > 0 && (
        <ul className="markers">
          {item.markers.map((marker) => (
            <li key={marker}>{marker}</li>
          ))}
        </ul>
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
        <p className="notice">Δεν υπάρχει ακόμα: τρέξε το βήμα analyze με κλειδί LLM.</p>
      </>
    );
  }

  const current = SECTIONS.find((item) => item.key === section)!;
  return (
    <>
      <h2>Persona Model</h2>
      <p className="hint">
        Από {persona.messages_analyzed} μηνύματα, μόνο από το κομμάτι εκμάθησης. Κάθε κάρτα δείχνει τα
        μηνύματα που τη στηρίζουν. Παραγωγή: {persona.generated_by}.
      </p>
      <div className="tabs">
        {SECTIONS.map((item) => (
          <button
            key={item.key}
            className={`tab ${section === item.key ? "active" : ""}`}
            onClick={() => setSection(item.key)}
          >
            {SECTION_LABELS[item.key]} ({persona.sections[item.key].length})
          </button>
        ))}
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
