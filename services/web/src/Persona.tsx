import { useEffect, useState } from "react";

type Excerpt = {
  id: string;
  source: string;
  title: string | null;
  author: string | null;
  is_subject: boolean;
  timestamp: string;
  text: string;
};
type Item = {
  // Each section uses some of these; the rest stay undefined.
  topic?: string;
  statement?: string;
  audience?: string;
  summary?: string;
  markers?: string[];
  pattern?: string;
  when?: string;
  evidence: Excerpt[];
};
type PersonaResponse =
  | { available: false }
  | {
      available: true;
      subject: string;
      generated_by: string;
      messages_analyzed: number;
      sections: Record<"knowledge" | "style" | "preferences" | "decision_patterns", Item[]>;
    };

const SECTIONS = [
  { key: "knowledge", title: "Γνώση", hint: "Τι ξέρει και τι ισχύει για τη ζωή του" },
  { key: "style", title: "Ύφος", hint: "Πώς γράφει, ανά συνομιλητή" },
  { key: "preferences", title: "Προτιμήσεις", hint: "Τι του αρέσει, τι αποφεύγει, τι θεωρεί σημαντικό" },
  { key: "decision_patterns", title: "Μοτίβα αποφάσεων", hint: "Πώς αποφασίζει" },
] as const;

const SOURCE_LABELS: Record<string, string> = {
  whatsapp: "chat",
  email: "email",
  document: "έγγραφο",
  note: "σημείωση",
};

function Evidence({ excerpts }: { excerpts: Excerpt[] }) {
  return (
    <details style={{ margin: "4px 0 0" }}>
      <summary style={{ cursor: "pointer", color: "#555", fontSize: 14 }}>
        Από πού βγήκε ({excerpts.length})
      </summary>
      {excerpts.map((excerpt) => (
        <blockquote
          key={excerpt.id}
          style={{ margin: "6px 0", padding: "6px 10px", borderLeft: "3px solid #bbb", background: "#f6f6f6" }}
        >
          <div style={{ fontSize: 12, color: "#666" }}>
            {SOURCE_LABELS[excerpt.source] ?? excerpt.source}
            {excerpt.title ? ` · ${excerpt.title}` : ""} · {excerpt.timestamp.slice(0, 10)} ·{" "}
            {excerpt.author ?? "—"}
          </div>
          <div style={{ whiteSpace: "pre-wrap", fontSize: 14 }}>{excerpt.text}</div>
        </blockquote>
      ))}
    </details>
  );
}

function ItemView({ item }: { item: Item }) {
  return (
    <li style={{ margin: "0 0 14px" }}>
      {item.topic && <span style={{ fontSize: 12, color: "#666" }}>{item.topic} · </span>}
      {item.audience && <strong>{item.audience}: </strong>}
      {item.pattern && <strong>{item.pattern} </strong>}
      {item.statement ?? item.summary}
      {item.when && <span style={{ color: "#444" }}>Πότε: {item.when}</span>}
      {item.markers && item.markers.length > 0 && (
        <ul style={{ margin: "4px 0 0", color: "#333", fontSize: 14 }}>
          {item.markers.map((marker) => (
            <li key={marker}>{marker}</li>
          ))}
        </ul>
      )}
      <Evidence excerpts={item.evidence} />
    </li>
  );
}

// The Persona Model, open for inspection: every claim shows the messages behind it.
export function Persona() {
  const [persona, setPersona] = useState<PersonaResponse | null>(null);

  useEffect(() => {
    fetch("/api/persona")
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then(setPersona)
      .catch(() => setPersona({ available: false }));
  }, []);

  if (persona === null) return <p>Φόρτωση του Persona Model…</p>;
  if (!persona.available) {
    return (
      <>
        <h2>Persona Model</h2>
        <p>Δεν υπάρχει ακόμα: τρέξε το βήμα analyze με κλειδί LLM.</p>
      </>
    );
  }

  return (
    <>
      <h2>Persona Model: {persona.subject}</h2>
      <p style={{ color: "#555", fontSize: 14 }}>
        Από {persona.messages_analyzed} μηνύματα (μόνο το κομμάτι εκμάθησης), με {persona.generated_by}.
        Κάθε γραμμή δείχνει τα μηνύματα που τη στηρίζουν.
      </p>
      {SECTIONS.map((section) => (
        <section key={section.key}>
          <h3 style={{ marginBottom: 2 }}>
            {section.title} ({persona.sections[section.key].length})
          </h3>
          <p style={{ margin: "0 0 8px", color: "#666", fontSize: 14 }}>{section.hint}</p>
          <ul style={{ paddingLeft: 20 }}>
            {persona.sections[section.key].map((item, index) => (
              <ItemView key={index} item={item} />
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
