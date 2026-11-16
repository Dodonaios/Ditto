import { useCallback, useEffect, useState } from "react";

import { type Footprint, type TwinInfo, getJson } from "./api";
import { Build } from "./Build";
import { DataView } from "./DataView";
import { EvalView } from "./EvalView";
import { Persona } from "./Persona";
import { Twin } from "./Twin";

type Step = "build" | "data" | "persona" | "twin" | "eval";

const STEPS: { key: Step; label: string }[] = [
  { key: "build", label: "0 Δημιουργία" },
  { key: "data", label: "1 Δεδομένα" },
  { key: "persona", label: "2 Persona Model" },
  { key: "twin", label: "3 Twin" },
  { key: "eval", label: "4 Αξιολόγηση" },
];

type State =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "ok"; footprint: Footprint; twin: TwinInfo };

function Logo() {
  // The original and its copy.
  return (
    <svg width="30" height="22" viewBox="0 0 30 22" aria-hidden="true">
      <circle cx="10" cy="11" r="9" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <circle
        cx="20"
        cy="11"
        r="9"
        fill="var(--accent-soft)"
        stroke="var(--accent)"
        strokeWidth="1.6"
        fillOpacity="0.85"
      />
    </svg>
  );
}

// The story the page tells, left to right: raw data, what was learned, the twin that answers.
export function App() {
  const [step, setStep] = useState<Step>("data");
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(() => {
    Promise.all([getJson<Footprint>("/api/footprint"), getJson<TwinInfo>("/api/twin")])
      .then(([footprint, twin]) => setState({ kind: "ok", footprint, twin }))
      .catch(() => setState({ kind: "error" }));
  }, []);
  useEffect(load, [load]);

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Logo />
          Ditto
        </div>
        <nav className="steps">
          {STEPS.map((item, index) => (
            <span key={item.key} style={{ display: "flex", alignItems: "center", gap: 4 }}>
              {index > 0 && <span className="step-arrow">›</span>}
              <button
                className={`step ${step === item.key ? "active" : ""}`}
                onClick={() => setStep(item.key)}
              >
                {item.label}
              </button>
            </span>
          ))}
        </nav>
      </header>

      {state.kind === "loading" && <p className="hint">Φόρτωση…</p>}
      {state.kind === "error" && <p className="notice">Το twin API δεν απαντά.</p>}
      {state.kind === "ok" && (
        <>
          <div className="meta">
            <span className={`tag ${state.footprint.data_source === "demo" ? "warn" : "accent"}`}>
              {state.footprint.data_source === "demo" ? "Συνθετικό παράδειγμα" : "Δικά σου δεδομένα"}
            </span>
            {state.twin.available && (
              <span>
                AI αντίγραφο: {state.twin.subject.name}
                {state.twin.snapshot ? ` · στιγμιότυπο ${state.twin.snapshot}` : ""}
              </span>
            )}
          </div>
          {step === "build" && (
            <Build
              onFinished={(next) => {
                load();
                setStep(next);
              }}
            />
          )}
          {step === "data" && <DataView footprint={state.footprint} />}
          {step === "persona" && <Persona />}
          {step === "twin" && <Twin info={state.twin} />}
          {step === "eval" && <EvalView />}
        </>
      )}
    </div>
  );
}
