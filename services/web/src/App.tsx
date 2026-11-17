import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";

import { type FaceInfo, type Footprint, type PersonaResponse, type TwinInfo, getJson, maskStyle } from "./api";
import { Build } from "./Build";
import { DataView } from "./DataView";
import { DittoLogo } from "./Ditto";
import { DittoScene } from "./DittoScene";
import { EvalView } from "./EvalView";
import { Persona } from "./Persona";
import { Twin } from "./Twin";

type Step = "build" | "data" | "persona" | "twin" | "eval";

const STEPS: { key: Step; label: string }[] = [
  { key: "build", label: "Δημιουργία" },
  { key: "data", label: "Δεδομένα" },
  { key: "persona", label: "Persona Model" },
  { key: "twin", label: "Twin" },
  { key: "eval", label: "Πιστότητα" },
];

// What the header and the person's card need, loaded once and again after a build.
type Overview = {
  footprint: Footprint;
  twin: TwinInfo;
  findings: number | null;
  portrait: string | null;
  mask: string | null;
  evaluated: boolean;
};

type State = { kind: "loading" } | { kind: "error" } | { kind: "ok"; overview: Overview };

async function optional<T>(url: string): Promise<T | null> {
  try {
    return await getJson<T>(url);
  } catch {
    return null;
  }
}

async function loadOverview(): Promise<Overview> {
  // All at once: none of them depends on another.
  const [footprint, twin, persona, face, evaluation] = await Promise.all([
    getJson<Footprint>("/api/footprint"),
    getJson<TwinInfo>("/api/twin"),
    optional<PersonaResponse>("/api/persona"),
    optional<FaceInfo>("/api/face"),
    optional<{ available: boolean }>("/api/eval"),
  ]);
  const findings =
    persona && persona.available
      ? Object.values(persona.sections).reduce((sum, items) => sum + items.length, 0)
      : null;
  return {
    footprint,
    twin,
    findings,
    portrait: face && face.available ? face.portrait : null,
    mask: face && face.available ? face.mask ?? null : null,
    evaluated: Boolean(evaluation?.available),
  };
}

function isDone(step: Step, overview: Overview): boolean {
  switch (step) {
    case "build":
    case "data":
      return overview.footprint.available;
    case "persona":
    case "twin":
      return overview.twin.available;
    case "eval":
      return overview.evaluated;
  }
}

function Stepper({ step, overview, onStep }: { step: Step; overview: Overview; onStep: (s: Step) => void }) {
  return (
    <nav className="stepper" aria-label="Βήματα">
      {STEPS.map((item, index) => {
        const done = isDone(item.key, overview);
        const state = step === item.key ? "current" : done ? "done" : "";
        return (
          <span key={item.key} style={{ display: "contents" }}>
            {index > 0 && <span className={`stepper-line ${done ? "done" : ""}`} />}
            <button className={`stepper-item ${state}`} onClick={() => onStep(item.key)}>
              <span className="stepper-dot">{done && step !== item.key ? "✓" : index}</span>
              {item.label}
            </button>
          </span>
        );
      })}
    </nav>
  );
}

function day(iso: string | null): string {
  if (!iso) return "άγνωστη ημερομηνία";
  return new Date(iso).toLocaleDateString("el-GR", { day: "numeric", month: "short", year: "numeric" });
}

// The person the twin copies: a card with its echo, as the copy beside the original.
function Person({ overview }: { overview: Overview }) {
  const { footprint, twin } = overview;
  const sources = footprint.available
    ? Object.values(footprint.sources).filter((counts) => Number(counts.kept ?? 0) > 0)
    : [];
  const messages = sources.reduce((sum, counts) => sum + Number(counts.messages ?? 0), 0);
  const name = twin.available ? twin.subject.name : footprint.available ? footprint.subject ?? "—" : "—";
  const demo = footprint.data_source === "demo";
  return (
    <section className="hero">
      <div className="echo">
        <div className="card">
          <div className={`person ${overview.portrait ? "" : "waiting"}`}>
            {overview.portrait ? (
              <img
                className="portrait"
                src={overview.portrait}
                alt=""
                style={maskStyle(overview.mask)}
              />
            ) : (
              // No face yet: Ditto, waiting for someone to copy.
              <DittoScene size={92} />
            )}
            <div>
              <div className="person-name">
                {name === "—" ? "Ditto" : name} <span className="mark">〃</span>
              </div>
              <div className="person-sub">
                {twin.available
                  ? `AI αντίγραφο · στιγμιότυπο ${day(twin.snapshot)}`
                  : name === "—"
                    ? "Περιμένει τα δεδομένα σου για να πάρει τη μορφή σου"
                    : "Δεν υπάρχει ακόμα twin"}
              </div>
            </div>
          </div>
          <div className="figures">
            <div>
              <div className="figure-value">{messages || "—"}</div>
              <div className="figure-name">μηνύματα</div>
            </div>
            <div>
              <div className="figure-value">{sources.length || "—"}</div>
              <div className="figure-name">πηγές</div>
            </div>
            <div>
              <div className="figure-value">{overview.findings ?? "—"}</div>
              <div className="figure-name">ευρήματα</div>
            </div>
            <div>
              <div className="figure-value">{twin.available ? twin.memories : "—"}</div>
              <div className="figure-name">αναμνήσεις</div>
            </div>
          </div>
        </div>
      </div>
      <div className="story">
        <p>
          {twin.available
            ? "Ένα αντίγραφο, φτιαγμένο από τα δικά του μηνύματα, emails, έγγραφα και σημειώσεις. Απαντά, γράφει και αποφασίζει όπως εκείνος, και δείχνει γιατί."
            : "Ένα twin φτιάχνεται από τα μηνύματα, τα emails, τα έγγραφα και τις σημειώσεις ενός ανθρώπου. Ξεκίνα από το βήμα 0."}
        </p>
        <p className="hint">
          {demo
            ? "Συνθετικό παράδειγμα: ο Άρης δεν υπάρχει. Τα ίδια βήματα τρέχουν σε πραγματικά δεδομένα, με τη συναίνεση όσων γράφουν."
            : "Τα δικά σου δεδομένα, σε αυτόν τον υπολογιστή, εκτός repo. Τα σβήνεις όποτε θες από το βήμα 0."}
        </p>
      </div>
    </section>
  );
}

// How the page moves from one view to the next: towards the step chosen, or a crossfade
// when it switches to other data. Browsers without view transitions just change.
type Motion = "forward" | "back" | "swap";

const TRANSITION_GRACE_MS = 500;

function transition(motion: Motion, update: () => void) {
  const doc = document as Document & {
    startViewTransition?: (change: () => void) => { skipTransition?: () => void };
  };
  const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  // A hidden page draws nothing, so a transition there would hold the change until it is shown.
  if (!doc.startViewTransition || still || document.visibilityState !== "visible") {
    update();
    return;
  }
  document.documentElement.dataset.motion = motion;
  // The change happens once: from the transition, or without it if the page is not drawing.
  let done = false;
  const change = () => {
    if (done) return;
    done = true;
    flushSync(update);
  };
  const started = doc.startViewTransition(change);
  window.setTimeout(() => {
    if (done) return;
    started.skipTransition?.();
    change();
  }, TRANSITION_GRACE_MS);
}

// The studio behind the page: soft lights (the person's sand, the copy's violet), rings
// spreading out like copies of copies, a faint grid and a fine grain. Still, so it costs nothing.
function Backdrop() {
  return (
    <div className="backdrop" aria-hidden="true">
      <div className="backdrop-grid" />
      <div className="backdrop-grain" />
    </div>
  );
}

// The story the page tells, left to right: raw data, what was learned, the twin, how faithful it is.
export function App() {
  const [step, setStep] = useState<Step>("data");
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(() => {
    loadOverview()
      .then((overview) => setState({ kind: "ok", overview }))
      .catch(() => setState({ kind: "error" }));
  }, []);
  useEffect(load, [load]);

  const demo = state.kind === "ok" && state.overview.footprint.data_source === "demo";
  // The side being switched to: the switch moves at once, the page follows when its data is in.
  const [pending, setPending] = useState<"demo" | "own" | null>(null);
  const shown = pending ?? (demo ? "demo" : "own");

  const go = (next: Step) => {
    if (next === step) return;
    const order = STEPS.findIndex((item) => item.key === next) - STEPS.findIndex((item) => item.key === step);
    transition(order > 0 ? "forward" : "back", () => setStep(next));
  };

  // Switch between the synthetic persona and your own data, without restarting anything.
  // An own twin with no data yet starts at step 0.
  async function choose(which: "demo" | "own") {
    if (pending || which === shown) return;
    setPending(which);
    try {
      const response = await fetch("/api/build/workspace", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: which }),
      });
      let next = step;
      if (response.ok) {
        const answer = (await response.json()) as { own_has_data: boolean };
        if (which === "own" && !answer.own_has_data) next = "build";
        else if (which === "demo" && step === "build") next = "data";
      }
      const overview = await loadOverview();
      transition("swap", () => {
        setState({ kind: "ok", overview });
        setStep(next);
        setPending(null);
      });
    } catch {
      setState({ kind: "error" });
      setPending(null);
    }
  }
  return (
    <div className={`page ${pending ? "switching" : ""}`}>
      <Backdrop />
      <header className="topbar">
        <div className="brand">
          <DittoLogo height={32} />
          <span className="brand-name">Ditto</span>
          <span className="brand-tagline">ο ίδιος, ξανά</span>
        </div>
        {state.kind === "ok" && (
          <div className="switch" data-active={shown} role="group" aria-label="Ποια δεδομένα">
            <button className={shown === "demo" ? "active" : ""} onClick={() => void choose("demo")}>
              Άρης · παράδειγμα
            </button>
            <button className={shown === "own" ? "active" : ""} onClick={() => void choose("own")}>
              Το δικό μου twin
            </button>
          </div>
        )}
      </header>

      {state.kind === "loading" && <p className="hint">Φόρτωση…</p>}
      {state.kind === "error" && <p className="notice">Το twin API δεν απαντά.</p>}
      {state.kind === "ok" && (
        <>
          <Stepper step={step} overview={state.overview} onStep={go} />
          <Person overview={state.overview} />
          <div className="stage" key={`${state.overview.footprint.data_source}-${step}`}>
            {step === "build" && (
              <Build
                key={state.overview.footprint.data_source}
                onChanged={load}
                onFinished={(next) => {
                  load();
                  go(next);
                }}
              />
            )}
            {step === "data" && <DataView footprint={state.overview.footprint} />}
            {step === "persona" && <Persona />}
            {step === "twin" && <Twin info={state.overview.twin} portrait={state.overview.portrait} mask={state.overview.mask} />}
            {step === "eval" && <EvalView />}
          </div>
        </>
      )}
    </div>
  );
}
