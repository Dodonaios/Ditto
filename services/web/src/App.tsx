import { useEffect, useState } from "react";

type Health = { status: string; service: string; version: string; schema_version: string };
type Footprint =
  | { available: false }
  | {
      available: true;
      subject: string | null;
      sources: Record<string, Record<string, number | string>>;
      split: { defined: boolean; train: number; held_out: number };
    };
type State =
  | { kind: "loading" }
  | { kind: "ok"; health: Health; footprint: Footprint }
  | { kind: "error" };

const SOURCE_LABELS: Record<string, string> = {
  whatsapp: "Chats (WhatsApp)",
  email: "Emails",
  document: "Έγγραφα",
  note: "Σημειώσεις",
};

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

const cell = { padding: "4px 12px 4px 0", textAlign: "left" as const };

// Shows that the twin API answers and what the ingest step produced. The chat comes next.
export function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    Promise.all([getJson<Health>("/api/health"), getJson<Footprint>("/api/footprint")])
      .then(([health, footprint]) => setState({ kind: "ok", health, footprint }))
      .catch(() => setState({ kind: "error" }));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", margin: "3rem auto", maxWidth: 640, padding: "0 16px" }}>
      <h1>Ditto</h1>
      {state.kind === "loading" && <p>Έλεγχος του twin API…</p>}
      {state.kind === "error" && <p>Το twin API δεν απαντά.</p>}
      {state.kind === "ok" && (
        <>
          <p>
            Το twin API απαντά (έκδοση {state.health.version}, σχήμα {state.health.schema_version}).
          </p>
          {state.footprint.available ? (
            <>
              <h2>Digital footprint: {state.footprint.subject}</h2>
              <table style={{ borderCollapse: "collapse" }}>
                <thead>
                  <tr>
                    <th style={cell}>Πηγή</th>
                    <th style={cell}>Συζητήσεις</th>
                    <th style={cell}>Μηνύματα</th>
                    <th style={cell}>Απορρίφθηκαν (χωρίς συναίνεση)</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(state.footprint.sources).map(([source, counts]) => (
                    <tr key={source}>
                      <td style={cell}>{SOURCE_LABELS[source] ?? source}</td>
                      <td style={cell}>{counts.kept ?? 0}</td>
                      <td style={cell}>{counts.messages ?? 0}</td>
                      <td style={cell}>{counts.rejected_no_consent ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p>
                Split: {state.footprint.split.train} μηνύματα για εκμάθηση,{" "}
                {state.footprint.split.held_out} κρατημένα στην άκρη για αξιολόγηση.
              </p>
            </>
          ) : (
            <p>Δεν υπάρχουν ακόμα κανονικοποιημένα δεδομένα: τρέξε πρώτα το ingest.</p>
          )}
        </>
      )}
    </main>
  );
}
