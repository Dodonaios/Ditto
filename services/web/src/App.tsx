import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";

import {
  type FaceInfo,
  type Footprint,
  type PersonaResponse,
  type ProfileCard,
  type ProfilesResponse,
  type TwinInfo,
  clearCache,
  count,
  counted,
  getCached,
  getJson,
  maskStyle,
  prefetch,
  profileName,
  settled,
} from "./api";
import { Build } from "./Build";
import { Compare } from "./Compare";
import { Loading } from "./Loading";
import { DataView } from "./DataView";
import { Files } from "./Files";
import { DITTO_BACKDROP, DittoLogo } from "./Ditto";
import { DittoScene } from "./DittoScene";
import { EvalView } from "./EvalView";
import { Analytics } from "./Analytics";
import { ChartIcon, ColumnsIcon, DocIcon, UsersIcon } from "./Icons";
import { Persona } from "./Persona";
import { FACE_CHANGED } from "./PhotoChoice";
import { Profiles } from "./Profiles";
import { StyleCard } from "./StyleCard";
import { Twin } from "./Twin";

type Step = "build" | "data" | "persona" | "twin" | "eval";

// What each step asks for first: loaded as the pointer comes over the step, so it is there
// when the step opens.
const STEP_DATA: Partial<Record<Step, string[]>> = {
  persona: ["/api/persona", "/api/psychometrics", "/api/style"],
  twin: ["/api/psychometrics", "/api/style"],
  eval: ["/api/eval"],
};

// From the raw data to the answers, in order. A twin that is ready opens at "Μίλα".
const STEPS: { key: Step; label: string; hint: string }[] = [
  { key: "build", label: "Δημιουργία", hint: "Ανέβασμα των exports και χτίσιμο του twin" },
  { key: "data", label: "Δεδομένα", hint: "Τι μπήκε από κάθε πηγή, και τι κρατήθηκε στην άκρη για το τεστ" },
  {
    key: "persona",
    label: "Τι έμαθε",
    hint: "Το Persona Model: γνώση, ύφος, προτιμήσεις, αποφάσεις, και το ψυχομετρικό προφίλ",
  },
  { key: "twin", label: "Μίλα", hint: "Chat, απόφαση ή κείμενο, με το «γιατί» δίπλα σε κάθε απάντηση" },
  { key: "eval", label: "Πιστότητα", hint: "Πόσο μοιάζουν οι απαντήσεις του με του πραγματικού ανθρώπου" },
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

// Through the steps' cache: the Persona Model and the report fetched here are the ones the
// steps show next, without loading them again.
async function optional<T>(url: string): Promise<T | null> {
  try {
    return await getCached<T>(url);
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
            <button
              className={`stepper-item ${state}`}
              onPointerEnter={() => prefetch(STEP_DATA[item.key] ?? [])}
              onFocus={() => prefetch(STEP_DATA[item.key] ?? [])}
              onClick={() => onStep(item.key)}
              title={item.hint}
              aria-label={item.label}
            >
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
              <img className="portrait twin-face" src={overview.portrait} alt="" style={maskStyle(overview.mask)} />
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
              <div className="figure-value">{messages ? count(messages) : "—"}</div>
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
              <div className="figure-value">{twin.available ? count(twin.memories) : "—"}</div>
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

// The person in one line, above every step but the chat (which has its own) and the data
// (which has the whole card).
function PersonBar({ overview, title }: { overview: Overview; title: string }) {
  const { footprint, twin } = overview;
  const sources = footprint.available
    ? Object.values(footprint.sources).filter((counts) => Number(counts.kept ?? 0) > 0)
    : [];
  const messages = sources.reduce((sum, counts) => sum + Number(counts.messages ?? 0), 0);
  const name = twin.available ? twin.subject.name : title;
  return (
    <section className="person-bar">
      {overview.portrait ? (
        <img className="portrait small twin-face" src={overview.portrait} alt="" style={maskStyle(overview.mask)} />
      ) : (
        <span className="portrait small empty twin-face">〃</span>
      )}
      <div className="person-bar-name">
        {name} <span className="mark">〃</span>
      </div>
      <div className="person-bar-sub">
        {twin.available ? `AI αντίγραφο · στιγμιότυπο ${day(twin.snapshot)}` : "Δεν υπάρχει ακόμα twin"}
        {messages > 0 &&
          ` · ${counted(messages, "μήνυμα", "μηνύματα")} από ${counted(sources.length, "πηγή", "πηγές")}`}
        {overview.findings !== null && ` · ${counted(overview.findings, "εύρημα", "ευρήματα")}`}
      </div>
    </section>
  );
}

// How the page moves from one view to the next: towards the step chosen, or a crossfade
// when it switches to other data. Browsers without view transitions just change.
type Motion = "forward" | "back" | "swap";

const TRANSITION_GRACE_MS = 500;
// How long a change of view waits for the new view's data before it moves anyway. The browser
// takes a picture of the new view as the move starts: taken while the view still says
// "loading", the content that arrives during the move is squeezed into that small picture.
const SETTLE_MS = 900;
const pause = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

function transition(motion: Motion, update: () => void) {
  const doc = document as Document & {
    startViewTransition?: (change: () => void) => {
      skipTransition?: () => void;
      ready?: Promise<void>;
      finished?: Promise<void>;
      updateCallbackDone?: Promise<void>;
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
  const started = doc.startViewTransition(async () => {
    change();
    // Let the new view ask for its data, wait for it, and let it draw what came.
    await pause(0);
    await settled(SETTLE_MS);
    await pause(30);
  });
  // A transition that is skipped (the page was hidden, or it took too long) rejects these:
  // expected, and nothing to report.
  for (const promise of [started.ready, started.finished, started.updateCallbackDone]) {
    promise?.catch(() => undefined);
  }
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

type View = "home" | "profile" | "compare" | "analytics" | "files";

// The page: a slim sidebar, and one of three screens. The twins, each a profile; one twin,
// told left to right (raw data, what was learned, the twin, how faithful it is); and two
// answers side by side.
export function App() {
  const [view, setView] = useState<View>("home");
  const [step, setStep] = useState<Step>("data");
  const [state, setState] = useState<State>({ kind: "loading" });
  const [profiles, setProfiles] = useState<ProfilesResponse | null>(null);
  // The twin being opened: the page follows once its data is in.
  const [pending, setPending] = useState<string | null>(null);
  // A twin opened for the first time with a large footprint: its memory is being prepared.
  const [preparing, setPreparing] = useState<string | null>(null);

  const load = useCallback(() => {
    clearCache();
    loadOverview()
      .then((overview) => setState({ kind: "ok", overview }))
      .catch(() => setState({ kind: "error" }));
  }, []);
  const loadProfiles = useCallback(() => {
    getJson<ProfilesResponse>("/api/profiles")
      .then(setProfiles)
      .catch(() => setState({ kind: "error" }));
  }, []);
  useEffect(() => {
    load();
    loadProfiles();
  }, [load, loadProfiles]);
  // Another photo chosen for the twin: its picture in the header and on its card follows.
  useEffect(() => {
    const changed = () => {
      load();
      loadProfiles();
    };
    window.addEventListener(FACE_CHANGED, changed);
    return () => window.removeEventListener(FACE_CHANGED, changed);
  }, [load, loadProfiles]);
  // The header, steps and card rise in once, when the page first opens; after that only the
  // view transitions move things, so nothing moves twice.
  useEffect(() => {
    const timer = window.setTimeout(() => (document.documentElement.dataset.ready = "1"), 900);
    return () => window.clearTimeout(timer);
  }, []);

  const activeId = (state.kind === "ok" ? state.overview.footprint.profile : null) ?? profiles?.active ?? "demo";
  const activeCard = profiles?.profiles.find((card) => card.id === activeId);

  const goStep = (next: Step) => {
    if (next === step) return;
    const order = STEPS.findIndex((item) => item.key === next) - STEPS.findIndex((item) => item.key === step);
    transition(order > 0 ? "forward" : "back", () => {
      setStep(next);
      window.scrollTo(0, 0);
    });
  };

  const goView = (next: View) => {
    if (next === view) return;
    if (next !== "profile") loadProfiles();
    transition("swap", () => {
      setView(next);
      window.scrollTo(0, 0);
    });
  };

  // Open a twin: show it, without restarting anything. A twin with no data starts at step 0.
  async function open(id: string, at?: Step) {
    if (pending) return;
    setPending(id);
    // The face of the twin being opened carries over to its page; no other card's does.
    document.querySelectorAll<HTMLElement>("[data-face]").forEach((element) => {
      element.style.viewTransitionName = element.dataset.face === id ? "twin-face" : "";
    });
    try {
      if (id !== activeId) {
        const response = await fetch("/api/build/workspace", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ active: id }),
        });
        if (!response.ok) throw new Error(String(response.status));
      }
      // Wait until the twin's memory is ready, saying so if it takes more than a moment.
      const began = Date.now();
      for (;;) {
        const { ready } = await getJson<{ ready: boolean }>("/api/twin/ready");
        if (ready) break;
        if (Date.now() - began > 600) setPreparing(id);
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
      }
      setPreparing(null);
      clearCache();
      const overview = await loadOverview();
      // A twin that can answer opens at the chat; one being built, where it stands.
      const next = at ?? (overview.twin.available ? "twin" : overview.footprint.available ? "data" : "build");
      transition("swap", () => {
        setState({ kind: "ok", overview });
        setStep(next);
        setView("profile");
        setPending(null);
        window.scrollTo(0, 0);
      });
    } catch {
      setState({ kind: "error" });
      setPending(null);
      setPreparing(null);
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

  // Asked already, inside the card. The builder deletes the twin's data; then the twin API
  // drops what it kept of it (memory index, corrections, replay tests).
  async function forget(card: ProfileCard) {
    const response = await fetch("/api/build/profiles/" + encodeURIComponent(card.id) + "/forget", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    });
    if (response.ok) {
      await fetch("/api/profiles/" + encodeURIComponent(card.id) + "/forget", { method: "POST" }).catch(
        () => undefined,
      );
    }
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
          className={"rail-item" + (view === "home" || view === "profile" ? " active" : "")}
          onClick={() => goView("home")}
          title="Τα twins σου"
          aria-label="Twins"
        >
          <UsersIcon size={20} />
          <span className="rail-label">Twins</span>
        </button>
        <button
          className={"rail-item" + (view === "compare" ? " active" : "")}
          onClick={() => goView("compare")}
          title="Το ίδιο μήνυμα σε δύο twins, ή σε ένα twin και στο baseline"
          aria-label="Σύγκριση"
        >
          <ColumnsIcon size={20} />
          <span className="rail-label">Σύγκριση</span>
        </button>
        <button
          className={"rail-item" + (view === "files" ? " active" : "")}
          onClick={() => goView("files")}
          title="Ό,τι ανέβασες σε κάθε twin, για να το δεις ή να το σβήσεις"
          aria-label="Αρχεία"
        >
          <DocIcon size={20} />
          <span className="rail-label">Αρχεία</span>
        </button>
        <button
          className={"rail-item" + (view === "analytics" ? " active" : "")}
          onClick={() => goView("analytics")}
          title="Η προσωπικότητα κάθε twin σε νούμερα"
          aria-label="Analytics"
        >
          <ChartIcon size={20} />
          <span className="rail-label">Analytics</span>
        </button>
      </nav>

      {preparing && (
        <div className="preparing" role="status">
          <span className="preparing-dot" aria-hidden="true" />
          Ετοιμάζεται η μνήμη του «
          {profiles?.profiles.find((card) => card.id === preparing)
            ? profileName(profiles.profiles.find((card) => card.id === preparing)!)
            : "twin"}
          ». Γίνεται μία φορά, και με πολλά μηνύματα παίρνει ένα-δύο λεπτά.
        </div>
      )}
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
                  onOpen={(id, at) => void open(id, at)}
                  onCreate={(label) => void create(label)}
                  onForget={(card) => void forget(card)}
                  onCompare={() => goView("compare")}
                />
              ) : (
                <Loading lines={4} />
              )}
            </div>
          </>
        )}

        {view === "files" && (
          <>
            {brand}
            <div className="stage" key="files">
              <Files active={activeId} />
            </div>
          </>
        )}

        {view === "analytics" && (
          <>
            {brand}
            <div className="stage" key="analytics">
              <Analytics active={activeId} />
            </div>
          </>
        )}

        {view === "compare" && (
          <>
            {brand}
            <div className="stage" key="compare">
              {profiles ? <Compare cards={profiles.profiles} /> : <Loading lines={4} />}
            </div>
          </>
        )}

        {view === "profile" && state.kind === "loading" && <Loading lines={5} />}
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
            {step === "data" && <Person key={activeId} overview={state.overview} title={name} />}
            {step !== "data" && step !== "twin" && <PersonBar key={activeId} overview={state.overview} title={name} />}
            {step === "persona" && (
              <div className="persona-style">
                <StyleCard fallback={null} />
              </div>
            )}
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
