import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";

import {
  type FaceInfo,
  type Footprint,
  type PersonaResponse,
  type ProfileCard,
  type ProfilesResponse,
  type TwinInfo,
  getJson,
  maskStyle,
  profileName,
} from "./api";
import { Build } from "./Build";
import { Compare } from "./Compare";
import { DataView } from "./DataView";
import { DITTO_BACKDROP, DittoLogo } from "./Ditto";
import { DittoScene } from "./DittoScene";
import { EvalView } from "./EvalView";
import { ChartIcon, ColumnsIcon, UsersIcon } from "./Icons";
import { Persona } from "./Persona";
import { Profiles } from "./Profiles";
import { StyleCard } from "./StyleCard";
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
    persona && persona.available ? Object.values(persona.sections).reduce((sum, items) => sum + items.length, 0) : null;
  return {
    footprint,
    twin,
    findings,
    portrait: face && face.available ? face.portrait : null,
    mask: face && face.available ? (face.mask ?? null) : null,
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
  return new Date(iso).toLocaleDateString("el-GR", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

// The person the twin copies: a card with its echo, as the copy beside the original.
function Person({ overview, title }: { overview: Overview; title: string }) {
  const { footprint, twin } = overview;
  const sources = footprint.available
    ? Object.values(footprint.sources).filter((counts) => Number(counts.kept ?? 0) > 0)
    : [];
  const messages = sources.reduce((sum, counts) => sum + Number(counts.messages ?? 0), 0);
  const name = twin.available ? twin.subject.name : title;
  const demo = footprint.data_source === "demo";
  return (
    <section className="hero">
      <div className="echo">
        <div className="card">
          <div className={`person ${overview.portrait ? "" : "waiting"}`}>
            {overview.portrait ? (
              <img className="portrait" src={overview.portrait} alt="" style={maskStyle(overview.mask)} />
            ) : (
              // No face yet: Ditto, waiting for someone to copy.
              <DittoScene size={92} />
            )}
            <div>
              <div className="person-name">
                {name} <span className="mark">〃</span>
              </div>
              <div className="person-sub">
                {twin.available
                  ? `AI αντίγραφο · στιγμιότυπο ${day(twin.snapshot)}`
                  : footprint.available
                    ? "Δεν υπάρχει ακόμα twin"
                    : "Περιμένει τα δεδομένα για να πάρει μορφή"}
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
      <StyleCard
        fallback={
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
        }
      />
    </section>
  );
}

// How the page moves from one view to the next: towards the step chosen, or a crossfade
// when it switches to other data. Browsers without view transitions just change.
type Motion = "forward" | "back" | "swap";

const TRANSITION_GRACE_MS = 500;

function transition(motion: Motion, update: () => void) {
  const doc = document as Document & {
    startViewTransition?: (change: () => void) => {
      skipTransition?: () => void;
    };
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
// spreading out like copies of copies, a faint grid, a big soft Ditto, and a fine grain.
// Still, so it costs nothing.
function Backdrop() {
  return (
    <div className="backdrop" aria-hidden="true">
      <div className="backdrop-grid" />
      <div className="backdrop-glow" />
      <div className="backdrop-ditto" style={{ backgroundImage: DITTO_BACKDROP }} />
      <div className="backdrop-grain" />
    </div>
  );
}

type View = "home" | "profile" | "compare";

// The page: a slim sidebar, and one of three screens. The twins, each a profile; one twin,
// told left to right (raw data, what was learned, the twin, how faithful it is); and two
// answers side by side.
export function App() {
  const [view, setView] = useState<View>("home");
  const [step, setStep] = useState<Step>("data");
  const [state, setState] = useState<State>({ kind: "loading" });
  const [profiles, setProfiles] = useState<ProfilesResponse | null>(null);
  const [storage, setStorage] = useState<"volume" | "folder">("volume");
  // The twin being opened: the page follows once its data is in.
  const [pending, setPending] = useState<string | null>(null);

  const load = useCallback(() => {
    loadOverview()
      .then((overview) => setState({ kind: "ok", overview }))
      .catch(() => setState({ kind: "error" }));
  }, []);
  const loadProfiles = useCallback(() => {
    getJson<ProfilesResponse>("/api/profiles")
      .then(setProfiles)
      .catch(() => setState({ kind: "error" }));
    getJson<{ storage: "volume" | "folder" }>("/api/build/workspace")
      .then((found) => setStorage(found.storage))
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    loadProfiles();
  }, [load, loadProfiles]);

  const activeId = (state.kind === "ok" ? state.overview.footprint.profile : null) ?? profiles?.active ?? "demo";
  const activeCard = profiles?.profiles.find((card) => card.id === activeId);

  const goStep = (next: Step) => {
    if (next === step) return;
    const order = STEPS.findIndex((item) => item.key === next) - STEPS.findIndex((item) => item.key === step);
    transition(order > 0 ? "forward" : "back", () => setStep(next));
  };

  const goView = (next: View) => {
    if (next === view) return;
    if (next !== "profile") loadProfiles();
    transition("swap", () => setView(next));
  };

  // Open a twin: show it, without restarting anything. A twin with no data starts at step 0.
  async function open(id: string, at?: Step) {
    if (pending) return;
    setPending(id);
    try {
      if (id !== activeId) {
        const response = await fetch("/api/build/workspace", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ active: id }),
        });
        if (!response.ok) throw new Error(String(response.status));
      }
      const overview = await loadOverview();
      const next = at ?? (overview.footprint.available ? "data" : "build");
      transition("swap", () => {
        setState({ kind: "ok", overview });
        setStep(next);
        setView("profile");
        setPending(null);
      });
    } catch {
      setState({ kind: "error" });
      setPending(null);
    }
  }

  async function create(label: string) {
    if (pending) return;
    setPending("new");
    try {
      const response = await fetch("/api/build/profiles", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label }),
      });
      if (!response.ok) throw new Error(String(response.status));
      const overview = await loadOverview();
      loadProfiles();
      transition("swap", () => {
        setState({ kind: "ok", overview });
        setStep("build");
        setView("profile");
        setPending(null);
      });
    } catch {
      setState({ kind: "error" });
      setPending(null);
    }
  }

  async function forget(card: ProfileCard) {
    const sure = window.confirm(
      "Να σβηστεί το twin «" +
        profileName(card) +
        "» από αυτόν τον υπολογιστή; Τα exports, η λίστα συναίνεσης και ό,τι χτίστηκε από αυτά. Δεν αναιρείται.",
    );
    if (!sure) return;
    await fetch("/api/build/profiles/" + encodeURIComponent(card.id) + "/forget", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    });
    load();
    loadProfiles();
  }

  const name =
    state.kind === "ok" && state.overview.twin.available
      ? state.overview.twin.subject.name
      : activeCard
        ? profileName(activeCard)
        : "Ditto";

  const brand = (
    <header className="topbar">
      <div className="brand">
        <span className="brand-name">Ditto</span>
        <span className="brand-tagline">ο ίδιος, ξανά</span>
      </div>
    </header>
  );

  return (
    <div className={"shell" + (pending ? " switching" : "")}>
      <Backdrop />
      <nav className="rail" aria-label="Ditto">
        <button className="rail-logo" onClick={() => goView("home")} title="Ditto: τα twins σου">
          <DittoLogo height={26} />
        </button>
        <button
          className={"rail-item" + (view !== "compare" ? " active" : "")}
          onClick={() => goView("home")}
          title="Twins"
          aria-label="Twins"
        >
          <UsersIcon size={20} />
        </button>
        <button
          className={"rail-item" + (view === "compare" ? " active" : "")}
          onClick={() => goView("compare")}
          title="Σύγκριση"
          aria-label="Σύγκριση"
        >
          <ColumnsIcon size={20} />
        </button>
        <button
          className="rail-item"
          onClick={() => void open(activeId, "eval")}
          title="Πιστότητα του twin που είναι ανοιχτό"
          aria-label="Πιστότητα"
        >
          <ChartIcon size={20} />
        </button>
      </nav>

      <main className="page">
        {state.kind === "error" && <p className="notice">Το twin API δεν απαντά.</p>}

        {view === "home" && (
          <>
            {brand}
            <div className="stage" key="home">
              {profiles ? (
                <Profiles
                  cards={profiles.profiles}
                  active={activeId}
                  canForget={storage === "volume"}
                  onOpen={(id, at) => void open(id, at)}
                  onCreate={(label) => void create(label)}
                  onForget={(card) => void forget(card)}
                  onCompare={() => goView("compare")}
                />
              ) : (
                <p className="hint">Φόρτωση…</p>
              )}
            </div>
          </>
        )}

        {view === "compare" && (
          <>
            {brand}
            <div className="stage" key="compare">
              {profiles ? <Compare cards={profiles.profiles} /> : <p className="hint">Φόρτωση…</p>}
            </div>
          </>
        )}

        {view === "profile" && state.kind === "loading" && <p className="hint">Φόρτωση…</p>}
        {view === "profile" && state.kind === "ok" && (
          <>
            <header className="topbar">
              <nav className="crumbs" aria-label="Πού είσαι">
                <button className="crumb" onClick={() => goView("home")}>
                  Twins
                </button>
                <span className="crumb-sep">›</span>
                <span className="crumb-here">{name}</span>
              </nav>
            </header>
            <Stepper step={step} overview={state.overview} onStep={goStep} />
            <Person key={activeId} overview={state.overview} title={name} />
            <div className="stage" key={activeId + "-" + step}>
              {step === "build" && (
                <Build
                  key={activeId}
                  onChanged={() => {
                    load();
                    loadProfiles();
                    goView("home");
                  }}
                  onFinished={(next) => {
                    load();
                    loadProfiles();
                    goStep(next);
                  }}
                />
              )}
              {step === "data" && <DataView footprint={state.overview.footprint} />}
              {step === "persona" && <Persona />}
              {step === "twin" && (
                <Twin
                  key={activeId}
                  info={state.overview.twin}
                  portrait={state.overview.portrait}
                  mask={state.overview.mask}
                />
              )}
              {step === "eval" && <EvalView />}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
