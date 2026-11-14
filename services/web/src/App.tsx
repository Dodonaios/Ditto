import { useEffect, useState } from "react";

type Health = { status: string; service: string; version: string; schema_version: string };
type State = { kind: "loading" } | { kind: "ok"; health: Health } | { kind: "error" };

// Phase 0 placeholder: shows whether the twin API answers. The chat arrives in Phase 7.
export function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    fetch("/api/health")
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then((health: Health) => setState({ kind: "ok", health }))
      .catch(() => setState({ kind: "error" }));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", margin: "3rem auto", maxWidth: 480, padding: "0 16px" }}>
      <h1>Ditto</h1>
      {state.kind === "loading" && <p>Έλεγχος του twin API…</p>}
      {state.kind === "ok" && (
        <p>
          Το twin API απαντά (έκδοση {state.health.version}, σχήμα {state.health.schema_version}).
        </p>
      )}
      {state.kind === "error" && <p>Το twin API δεν απαντά.</p>}
    </main>
  );
}
