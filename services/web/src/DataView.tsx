import type { Footprint } from "./api";
import { SOURCES } from "./Icons";

const UNITS: Record<string, string> = {
  whatsapp: "συζητήσεις",
  email: "threads",
  document: "έγγραφα",
  note: "σημειώσεις",
};

// Step 1: what went in, what was refused for lack of consent, what is kept aside for the eval.
export function DataView({ footprint }: { footprint: Footprint }) {
  if (!footprint.available) {
    return (
      <p className="notice">
        {footprint.data_source === "own"
          ? "Ο φάκελος DATA_DIR δεν έχει ακόμα δεδομένα. Ανέβασέ τα από το βήμα 0, ή τρέξε το ingest."
          : "Δεν υπάρχουν ακόμα κανονικοποιημένα δεδομένα: ξεκίνα από το βήμα 0."}
      </p>
    );
  }

  const total = footprint.split.train + footprint.split.held_out;
  const trainShare = total ? (100 * footprint.split.train) / total : 0;
  return (
    <>
      <h2>Το ψηφιακό αποτύπωμα</h2>
      <p className="hint">
        Τι μπήκε από κάθε πηγή. Μια συζήτηση μπαίνει μόνο αν έχουν συναινέσει όλοι όσοι γράφουν σε αυτήν· οι
        υπόλοιπες δεν γράφονται πουθενά.
      </p>
      <div className="stats">
        {Object.entries(footprint.sources).map(([source, counts]) => {
          const kept = Number(counts.kept ?? 0);
          const found = Number(counts.found ?? kept);
          const refused = Number(counts.rejected_no_consent ?? 0);
          const meta = SOURCES[source];
          const Icon = meta?.icon;
          return (
            <div className="card" key={source}>
              <div className="source-head">
                {Icon && (
                  <span className="source-icon">
                    <Icon />
                  </span>
                )}
                {meta?.label ?? source}
              </div>
              <div className="stat-number">{kept}</div>
              <div className="stat-label">
                {UNITS[source] ?? "συζητήσεις"} · {counts.messages ?? 0} μηνύματα
              </div>
              {found > 0 && (
                <div className="meter" title={`${kept} από ${found}`}>
                  <span className="kept" style={{ width: `${(100 * kept) / found}%` }} />
                  <span className="refused" style={{ width: `${(100 * refused) / found}%` }} />
                </div>
              )}
              {refused > 0 && (
                <div className="stat-rejected">
                  {refused} από {found} απορρίφθηκαν: κάποιος δεν έχει συναινέσει
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="card split">
        <h3>Ο διαχωρισμός, μία φορά για πάντα</h3>
        <p className="hint" style={{ marginBottom: 10 }}>
          Το τέλος κάθε διαλόγου κρατιέται στην άκρη πριν από οτιδήποτε άλλο. Το twin δεν το βλέπει ποτέ· με
          αυτό μετράμε πόσο πιστά απαντά.
        </p>
        <div className="meter">
          <span className="train" style={{ width: `${trainShare}%` }} />
          <span className="held" style={{ width: `${100 - trainShare}%` }} />
        </div>
        <div className="legend">
          <span>
            <i style={{ background: "var(--sand)" }} />
            {footprint.split.train} μηνύματα για μάθηση
          </span>
          <span>
            <i style={{ background: "var(--violet)" }} />
            {footprint.split.held_out} στην άκρη, για την πιστότητα
          </span>
        </div>
      </div>
    </>
  );
}
