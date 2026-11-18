// Beside the chat: the twin's Big Five, from its psychometric profile, at a glance. Only for
// the person to read; the twin itself never sees it.
import { useEffect, useState } from "react";

import { type PsychometricsResponse, TRAIT_NAMES, getCached } from "./api";
import { TraitMeter } from "./TraitMeter";

export function PersonalityCard() {
  const [found, setFound] = useState<PsychometricsResponse | null>(null);
  useEffect(() => {
    getCached<PsychometricsResponse>("/api/psychometrics")
      .then(setFound)
      .catch(() => setFound({ available: false }));
  }, []);

  if (!found || !found.available) return null;
  return (
    <aside className="card personality-card">
      <h3>Προσωπικότητα</h3>
      {found.traits.map((row) => (
        <div className="personality-row" key={row.trait}>
          <span>{TRAIT_NAMES[row.trait] ?? row.trait}</span>
          <TraitMeter level={row.level} certainty={row.certainty} statement={row.statement} />
        </div>
      ))}
      <p className="hint" style={{ margin: "8px 0 0" }}>
        Από το ψυχομετρικό προφίλ. Το twin δεν το βλέπει: φέρεται όπως δείχνουν τα μηνύματα, όχι όπως λέει μια ετικέτα.
      </p>
    </aside>
  );
}
