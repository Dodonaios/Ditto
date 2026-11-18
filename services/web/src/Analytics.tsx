// Analytics: every built twin side by side, its personality in numbers. Counted from what
// was built (the psychometric profile, the style fingerprint, the Persona Model, the memory,
// the corrections, the replay test); a twin without one of them shows that it has none.
import { useEffect, useState } from "react";

import { type AnalyticsResponse, type AnalyticsTwin, TRAIT_NAMES, getJson, maskStyle } from "./api";
import { Loading } from "./Loading";
import { TraitMeter } from "./TraitMeter";

const TRAITS = ["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"];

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

// How far apart two Big Five profiles are, in words (0 = the same, 2 = opposite ends).
const closeness = (gap: number) =>
  gap < 0.5 ? "πολύ κοντά" : gap < 1 ? "κοντά" : gap < 1.5 ? "διαφορετικοί" : "πολύ διαφορετικοί";

function Head({ twins }: { twins: AnalyticsTwin[] }) {
  return (
    <thead>
      <tr>
        <th />
        {twins.map((twin) => (
          <th key={twin.id} scope="col">
            <span className="analytics-twin">
              {twin.portrait ? (
                <img className="portrait tiny" src={twin.portrait} alt="" style={maskStyle(twin.mask)} />
              ) : (
                <span className="portrait tiny empty">〃</span>
              )}
              {twin.name ?? twin.id}
            </span>
          </th>
        ))}
      </tr>
    </thead>
  );
}

function Missing({ text }: { text: string }) {
  return <span className="analytics-missing">{text}</span>;
}

export function Analytics() {
  const [found, setFound] = useState<AnalyticsResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getJson<AnalyticsResponse>("/api/analytics")
      .then(setFound)
      .catch(() => setFailed(true));
  }, []);

  if (failed) return <p className="notice">Το twin API δεν απαντά.</p>;
  if (found === null) return <Loading lines={6} />;
  const { twins, highlights } = found;
  if (twins.length === 0) {
    return (
      <section>
        <h2>Analytics</h2>
        <p className="notice">Δεν υπάρχει ακόμα κανένα χτισμένο twin.</p>
      </section>
    );
  }
  const nameOf = (id: string) => twins.find((twin) => twin.id === id)?.name ?? id;
  const tiles = [
    highlights.most_different && {
      // With one pair only, it is simply how far apart the two are.
      label: highlights.most_alike ? "Πιο διαφορετικοί" : "Απόσταση στο Big Five",
      value: highlights.most_different.twins.map(nameOf).join(" · "),
      note: `${number(highlights.most_different.distance, 2)} από 2: ${closeness(highlights.most_different.distance)}`,
    },
    highlights.most_alike && {
      label: "Πιο κοντινοί",
      value: highlights.most_alike.twins.map(nameOf).join(" · "),
      note: `απόσταση στο Big Five ${number(highlights.most_alike.distance, 2)} από 2`,
    },
    highlights.tersest && {
      label: "Πιο λακωνικός",
      value: nameOf(highlights.tersest.twin),
      note: `${number(highlights.tersest.words)} λέξεις ανά μήνυμα`,
    },
    highlights.most_faithful && {
      label: "Πιο πιστό twin",
      value: nameOf(highlights.most_faithful.twin),
      note: `κερδίζει το baseline ${highlights.most_faithful.wins}–${highlights.most_faithful.losses}`,
    },
  ].filter(Boolean) as { label: string; value: string; note: string }[];

  return (
    <section className="analytics">
      <h2>Analytics</h2>
      <p className="hint">
        Η προσωπικότητα κάθε twin σε νούμερα, δίπλα-δίπλα. Όλα μετρήθηκαν από ό,τι χτίστηκε: το ψυχομετρικό προφίλ, το
        αποτύπωμα ύφους, το Persona Model, τη μνήμη, τις διορθώσεις και το τεστ πιστότητας. Για κάθε επίπεδο, το ποντίκι
        δείχνει τη βεβαιότητα και τι το δείχνει.
      </p>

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
            <Head twins={twins} />
            <tbody>
              {TRAITS.map((trait) => (
                <tr key={trait}>
                  <th scope="row">{TRAIT_NAMES[trait]}</th>
                  {twins.map((twin) => {
                    const item = twin.personality?.traits.find((row) => row.trait === trait);
                    return (
                      <td key={twin.id}>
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
            <Head twins={twins} />
            <tbody>
              {Object.entries(SITUATIONS).map(([key, label]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {twins.map((twin) => {
                    const answer = twin.personality?.situations.find((row) => row.situation === key)?.answer;
                    return (
                      <td key={twin.id} title={answer}>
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
        <h3>Πώς γράφει</h3>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head twins={twins} />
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
                  {twins.map((twin) => (
                    <td key={twin.id} className="num">
                      {twin.style ? show(twin.style) : <Missing text="—" />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card analytics-block">
        <h3>Τι έμαθε, και πόσο πιστό είναι</h3>
        <div className="analytics-scroll">
          <table className="analytics-table">
            <Head twins={twins} />
            <tbody>
              <tr>
                <th scope="row">Μηνύματα · πηγές</th>
                {twins.map((twin) => (
                  <td key={twin.id} className="num">
                    {twin.messages} · {twin.sources}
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
                  {twins.map((twin) => (
                    <td key={twin.id} className="num">
                      {twin.persona ? twin.persona[key] : <Missing text="—" />}
                    </td>
                  ))}
                </tr>
              ))}
              <tr>
                <th scope="row">Κύρια θέματα</th>
                {twins.map((twin) => (
                  <td key={twin.id}>
                    {twin.persona && twin.persona.topics.length > 0 ? (
                      <span className="chips">
                        {twin.persona.topics.map((topic) => (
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
                <th scope="row">Αναμνήσεις</th>
                {twins.map((twin) => (
                  <td key={twin.id} className="num">
                    {twin.memories ?? <Missing text="—" />}
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row">Διορθώσεις</th>
                {twins.map((twin) => (
                  <td key={twin.id} className="num">
                    {twin.corrections}
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row">Πιστότητα (νίκες–ήττες)</th>
                {twins.map((twin) => (
                  <td key={twin.id} className="num">
                    {twin.fidelity ? `${twin.fidelity.wins}–${twin.fidelity.losses}` : <Missing text="χωρίς τεστ" />}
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
