// Analytics: one twin's personality in numbers, the one open on the page to start with.
// "Σύγκρινε με" adds other twins, or the baseline (the same LLM, told only the name), as
// columns beside it. Everything is counted from what was built; nothing is estimated here,
// and a twin without a profile or a test says so.
import { useEffect, useState } from "react";

import {
  type AnalyticsResponse,
  type AnalyticsTwin,
  type TestWrites,
  TRAIT_NAMES,
  fidelityPhrase,
  getJson,
  maskStyle,
} from "./api";
import { Loading } from "./Loading";
import { TraitMeter } from "./TraitMeter";

const TRAITS = ["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"];
const LEVEL: Record<string, number> = { low: 0, medium: 1, high: 2 };

const SITUATIONS: Record<string, string> = {
  someone_is_late: "Όταν κάποιος αργεί",
  criticised: "Όταν δέχεται κριτική",
  asked_a_favour: "Όταν του ζητούν χάρη",
  under_pressure: "Όταν πιέζεται",
  someone_upset: "Όταν κάποιος στεναχωριέται",
  disagrees: "Όταν διαφωνεί",
};

const number = (value: number, digits = 1) =>
  value.toLocaleString("el-GR", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
const percent = (value: number) => `${Math.round(value * 100)}%`;

// How far apart two Big Five profiles are: the mean gap over the traits both have known, from
// 0 (the same) to 2 (opposite ends). Null with fewer than three traits in common.
function distance(a: AnalyticsTwin, b: AnalyticsTwin): number | null {
  const levels = (twin: AnalyticsTwin) =>
    Object.fromEntries(
      (twin.personality?.traits ?? []).filter((row) => row.level in LEVEL).map((row) => [row.trait, LEVEL[row.level]]),
    );
  const left = levels(a);
  const right = levels(b);
  const shared = TRAITS.filter((trait) => trait in left && trait in right);
  if (shared.length < 3) return null;
  return shared.reduce((sum, trait) => sum + Math.abs(left[trait] - right[trait]), 0) / shared.length;
}

const closeness = (gap: number) =>
  gap < 0.5 ? "πολύ κοντά" : gap < 1 ? "κοντά" : gap < 1.5 ? "διαφορετικοί" : "πολύ διαφορετικοί";

// The engine a twin's column shows from its test: the LoRA + LLM when it was measured, else the twin.
const engineOf = (twin: AnalyticsTwin) => (twin.test?.engines.both ? "both" : "twin");

type Column =
  | { kind: "twin"; key: string; twin: AnalyticsTwin }
  | { kind: "baseline"; key: "baseline" }
  | { kind: "real"; key: "real" };

function Missing({ text, title }: { text: string; title?: string }) {
  return (
    <span className="analytics-missing" title={title}>
      {text}
    </span>
  );
}

const NO_PROFILE = "Το baseline δεν έχει προφίλ: είναι το ίδιο LLM και ξέρει μόνο το όνομα.";

function Head({ columns, test = false }: { columns: Column[]; test?: boolean }) {
  return (
    <thead>
      <tr>
        <th />
        {columns.map((column) => (
          <th key={column.key} scope="col">
            {column.kind === "twin" ? (
              <span className="analytics-twin">
                {column.twin.portrait ? (
                  <img
                    className="portrait tiny"
                    src={column.twin.portrait}
                    alt=""
                    style={maskStyle(column.twin.mask)}
                  />
                ) : (
                  <span className="portrait tiny empty">〃</span>
                )}
                {column.twin.name ?? column.twin.id}
                {test && <span className="analytics-sub">twin</span>}
              </span>
            ) : column.kind === "baseline" ? (
              <span className="analytics-twin">
                Baseline <span className="analytics-sub">μόνο το όνομα</span>
              </span>
            ) : (
              <span className="analytics-twin">Πραγματικές απαντήσεις</span>
            )}
          </th>
        ))}
      </tr>
    </thead>
  );
}

export function Analytics({ active }: { active: string }) {
  const [found, setFound] = useState<AnalyticsResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const [others, setOthers] = useState<string[]>([]);
  const [baseline, setBaseline] = useState(false);

  useEffect(() => {
    getJson<AnalyticsResponse>("/api/analytics")
      .then(setFound)
      .catch(() => setFailed(true));
  }, []);

  if (failed) return <p className="notice">Το twin API δεν απαντά.</p>;
  if (found === null) return <Loading lines={6} />;
  const twins = found.twins;
  if (twins.length === 0) {
    return (
      <section>
        <h2>Analytics</h2>
        <p className="notice">Δεν υπάρχει ακόμα κανένα χτισμένο twin.</p>
      </section>
    );
  }

  const firstId = chosen ?? (twins.some((twin) => twin.id === active) ? active : twins[0].id);
  const main = twins.find((twin) => twin.id === firstId) ?? twins[0];
  const compared = twins.filter((twin) => twin.id !== main.id && others.includes(twin.id));
  const shown = [main, ...compared];
  const mainTest = main.test;
  const hasBaseline = Boolean(mainTest?.engines.baseline);
  const withBaseline = baseline && hasBaseline;
  const columns: Column[] = [
    ...shown.map((twin) => ({ kind: "twin" as const, key: twin.id, twin })),
    ...(withBaseline ? [{ kind: "baseline" as const, key: "baseline" as const }] : []),
  ];
  // The person's own replies from the test, beside the engines, when one twin is shown.
  const testColumns: Column[] = [
    ...columns,
    ...(shown.length === 1 && mainTest?.real ? [{ kind: "real" as const, key: "real" as const }] : []),
  ];

  const toggle = (id: string) =>
    setOthers((list) => (list.includes(id) ? list.filter((item) => item !== id) : [...list, id]));

  const tiles: { label: string; value: string; note: string }[] = [];
  if (main.fidelity) {
    tiles.push({
      label: "Πιστότητα",
      value: fidelityPhrase(main.fidelity.wins, main.fidelity.losses),
      note: `τυφλός κριτής, ${mainTest?.cases ?? "?"} απαντήσεις που κρατήθηκαν στην άκρη`,
    });
  }
  for (const other of compared) {
    const gap = distance(main, other);
    if (gap !== null) {
      tiles.push({
        label: "Απόσταση στο Big Five",
        value: `${other.name ?? other.id}: ${number(gap, 2)} από 2`,
        note: closeness(gap),
      });
    }
  }
  if (withBaseline && mainTest) {
    const twinStyle = mainTest.engines[engineOf(main)]?.style;
    const baseStyle = mainTest.engines.baseline?.style;
    if (twinStyle != null && baseStyle != null) {
      tiles.push({
        label: "Ύφος κατά τον κριτή",
        value: `${number(twinStyle)} έναντι ${number(baseStyle)}`,
        note: "twin έναντι baseline, από 1 έως 5",
      });
    }
  }

  // A row of the test section: how one column writes, or what the judge said of it.
  const writesOf = (column: Column): TestWrites | null => {
    if (column.kind === "real") return mainTest?.real ?? null;
    if (column.kind === "baseline") return mainTest?.engines.baseline?.writes ?? null;
    return column.twin.test?.engines[engineOf(column.twin)]?.writes ?? null;
  };
  const judgedOf = (column: Column) => {
    if (column.kind === "real") return null;
    if (column.kind === "baseline") return mainTest?.engines.baseline ?? null;
    return column.twin.test?.engines[engineOf(column.twin)] ?? null;
  };

  return (
    <section className="analytics">
      <h2>Analytics</h2>
      <p className="hint">
        Η προσωπικότητα ενός twin σε νούμερα, μετρημένα από ό,τι χτίστηκε: το ψυχομετρικό προφίλ, το αποτύπωμα ύφους, το
        Persona Model, τη μνήμη, τις διορθώσεις και το τεστ πιστότητας. Για κάθε επίπεδο, το ποντίκι δείχνει τη
        βεβαιότητα και τι το δείχνει.
      </p>

      <div className="analytics-controls">
        <label className="twin-pick">
          <span className="hint" style={{ margin: 0 }}>
            Twin
          </span>
          <select
            value={main.id}
            onChange={(event) => {
              setChosen(event.target.value);
              setOthers((list) => list.filter((item) => item !== event.target.value));
            }}
            aria-label="Ποιο twin"
          >
            {twins.map((twin) => (
              <option key={twin.id} value={twin.id}>
                {twin.name ?? twin.id}
              </option>
            ))}
          </select>
        </label>
        <div className="analytics-compare" role="group" aria-label="Σύγκρινε με">
          <span className="hint" style={{ margin: 0 }}>
            Σύγκρινε με
          </span>
          {twins
            .filter((twin) => twin.id !== main.id)
            .map((twin) => (
              <button
                key={twin.id}
                className={`chip-toggle ${others.includes(twin.id) ? "on" : ""}`}
                aria-pressed={others.includes(twin.id)}
                onClick={() => toggle(twin.id)}
              >
                {twin.name ?? twin.id}
              </button>
            ))}
          <button
            className={`chip-toggle ${withBaseline ? "on" : ""}`}
            aria-pressed={withBaseline}
            disabled={!hasBaseline}
            title={
              hasBaseline
                ? "Το ίδιο LLM, που ξέρει μόνο το όνομα: από το τεστ πιστότητας αυτού του twin"
                : "Χρειάζεται πρώτα ένα τεστ πιστότητας αυτού του twin"
            }
            onClick={() => setBaseline((value) => !value)}
          >
            Baseline
          </button>
        </div>
      </div>

      {tiles.length > 0 && (
        <div className="analytics-tiles">
          {tiles.map((tile) => (
            <div className="card analytics-tile" key={tile.label}>
              <div className="analytics-tile-label">{tile.label}</div>
              <div className="analytics-tile-value">{tile.value}</div>
              <div className="analytics-tile-note">{tile.note}</div>
            </div>
          ))}
        </div>
      )}

      <div className="card analytics-block">
        <h3>Big Five</h3>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head columns={columns} />
            <tbody>
              {TRAITS.map((trait) => (
                <tr key={trait}>
                  <th scope="row">{TRAIT_NAMES[trait]}</th>
                  {columns.map((column) => {
                    if (column.kind !== "twin")
                      return (
                        <td key={column.key}>
                          <Missing text="—" title={NO_PROFILE} />
                        </td>
                      );
                    const item = column.twin.personality?.traits.find((row) => row.trait === trait);
                    return (
                      <td key={column.key}>
                        {item ? (
                          <TraitMeter level={item.level} certainty={item.certainty} statement={item.statement} />
                        ) : (
                          <Missing text="χωρίς προφίλ" />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card analytics-block">
        <h3>Τι κάνει όταν…</h3>
        <div className="analytics-scroll">
          <table className="analytics-table text">
            <Head columns={columns} />
            <tbody>
              {Object.entries(SITUATIONS).map(([key, label]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {columns.map((column) => {
                    if (column.kind !== "twin")
                      return (
                        <td key={column.key}>
                          <Missing text="—" title={NO_PROFILE} />
                        </td>
                      );
                    const answer = column.twin.personality?.situations.find((row) => row.situation === key)?.answer;
                    return (
                      <td key={column.key} title={answer}>
                        {answer ? (
                          answer.length > 140 ? (
                            `${answer.slice(0, 140)}…`
                          ) : (
                            answer
                          )
                        ) : (
                          <Missing text="άγνωστο" />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card analytics-block">
        <h3>Πώς γράφει στα chats</h3>
        <p className="hint" style={{ marginTop: 0 }}>
          Από τα δικά του μηνύματα, σε όλους μαζί. Τα emails, που είναι πολύ μεγαλύτερα, μετριούνται χωριστά.
        </p>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head columns={columns} />
            <tbody>
              {(
                [
                  ["Λέξεις ανά μήνυμα", (s) => number(s.words)],
                  ["Μηνύματα στη σειρά", (s) => number(s.burst, 2)],
                  ["Emoji", (s) => percent(s.emoji)],
                  ["Greeklish", (s) => percent(s.greeklish)],
                  ["Ξεκινά με κεφαλαίο", (s) => percent(s.capitals)],
                ] as [string, (s: NonNullable<AnalyticsTwin["style"]>) => string][]
              ).map(([label, show]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {columns.map((column) => (
                    <td key={column.key} className="num">
                      {column.kind !== "twin" ? (
                        <Missing text="—" title="Το baseline δεν έχει δικά του μηνύματα. Δες το τεστ πιστότητας." />
                      ) : column.twin.style ? (
                        show(column.twin.style)
                      ) : (
                        <Missing text="—" />
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card analytics-block">
        <h3>Στο τεστ πιστότητας</h3>
        <p className="hint" style={{ marginTop: 0 }}>
          Πώς έγραψε κάθε μηχανή στις απαντήσεις που κρατήθηκαν στην άκρη, και τι είπε ο τυφλός κριτής.
          {testColumns.some((column) => column.kind === "real") &&
            " Όσο πιο κοντά στις πραγματικές απαντήσεις, τόσο πιο πιστό."}
        </p>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head columns={testColumns} test />
            <tbody>
              {(
                [
                  ["Λέξεις ανά μήνυμα", (w) => number(w.words)],
                  ["Μηνύματα ανά απάντηση", (w) => number(w.burst, 2)],
                  ["Emoji", (w) => percent(w.emoji)],
                  ["Greeklish", (w) => percent(w.greeklish)],
                  ["Ξεκινά με κεφαλαίο", (w) => percent(w.capitals)],
                ] as [string, (w: TestWrites) => string][]
              ).map(([label, show]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {testColumns.map((column) => {
                    const writes = writesOf(column);
                    return (
                      <td key={column.key} className="num">
                        {writes ? show(writes) : <Missing text="χωρίς τεστ" />}
                      </td>
                    );
                  })}
                </tr>
              ))}
              {(
                [
                  ["Κριτής: ύφος (1–5)", "style"],
                  ["Κριτής: νόημα (1–5)", "meaning"],
                ] as [string, "style" | "meaning"][]
              ).map(([label, key]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {testColumns.map((column) => {
                    const judged = judgedOf(column);
                    const value = judged?.[key];
                    return (
                      <td key={column.key} className="num">
                        {column.kind === "real" ? (
                          <Missing text="—" />
                        ) : value != null ? (
                          number(value)
                        ) : (
                          <Missing text="χωρίς τεστ" />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr>
                <th scope="row">Απέναντι στο baseline</th>
                {testColumns.map((column) => {
                  const judged = judgedOf(column);
                  return (
                    <td key={column.key}>
                      {column.kind !== "twin" ? (
                        <Missing text="—" />
                      ) : judged?.wins != null && judged.losses != null ? (
                        fidelityPhrase(judged.wins, judged.losses)
                      ) : (
                        <Missing text="χωρίς τεστ" />
                      )}
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className="card analytics-block">
        <h3>Τι έμαθε</h3>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head columns={columns} />
            <tbody>
              <tr>
                <th scope="row">Μηνύματα · πηγές</th>
                {columns.map((column) => (
                  <td key={column.key} className="num">
                    {column.kind === "twin" ? (
                      `${column.twin.messages} · ${column.twin.sources}`
                    ) : (
                      <Missing text="—" title={NO_PROFILE} />
                    )}
                  </td>
                ))}
              </tr>
              {(
                [
                  ["Γνώσεις", "knowledge"],
                  ["Προφίλ ύφους", "style"],
                  ["Κινήσεις", "moves"],
                  ["Προτιμήσεις", "preferences"],
                  ["Μοτίβα αποφάσεων", "decision_patterns"],
                ] as [string, "knowledge" | "style" | "moves" | "preferences" | "decision_patterns"][]
              ).map(([label, key]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {columns.map((column) => {
                    const value = column.kind === "twin" ? column.twin.persona?.[key] : undefined;
                    return (
                      <td key={column.key} className="num">
                        {column.kind !== "twin" ? (
                          <Missing text="—" title={NO_PROFILE} />
                        ) : value != null ? (
                          value
                        ) : (
                          <Missing
                            text="—"
                            title={
                              key === "moves"
                                ? "Δεν καταγράφηκαν: το Persona Model φτιάχτηκε πριν η ανάλυση αρχίσει να τις γράφει"
                                : undefined
                            }
                          />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr>
                <th scope="row">Κύρια θέματα</th>
                {columns.map((column) => (
                  <td key={column.key}>
                    {column.kind === "twin" && column.twin.persona && column.twin.persona.topics.length > 0 ? (
                      <span className="chips">
                        {column.twin.persona.topics.map((topic) => (
                          <span className="chip" key={topic}>
                            {topic}
                          </span>
                        ))}
                      </span>
                    ) : (
                      <Missing text="—" />
                    )}
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row">Αναμνήσεις · διορθώσεις</th>
                {columns.map((column) => (
                  <td key={column.key} className="num">
                    {column.kind === "twin" ? (
                      `${column.twin.memories ?? "—"} · ${column.twin.corrections}`
                    ) : (
                      <Missing text="—" title={NO_PROFILE} />
                    )}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
