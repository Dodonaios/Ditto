import type { Footprint } from "./api";

const SOURCES: Record<string, { label: string; unit: string }> = {
  whatsapp: { label: "Chats", unit: "συζητήσεις" },
  email: { label: "Emails", unit: "threads" },
  document: { label: "Έγγραφα", unit: "έγγραφα" },
  note: { label: "Σημειώσεις", unit: "σημειώσεις" },
};

// Step 1: what went in, what was refused for lack of consent, what is kept aside for the eval.
export function DataView({ footprint }: { footprint: Footprint }) {
  if (!footprint.available) {
    return (
      <p className="notice">
        {footprint.data_source === "own"
          ? "Το .env σου ορίζει DATA_DIR, άρα εδώ φαίνονται τα δικά σου δεδομένα, και ο φάκελος δεν έχει ακόμα τίποτα: τρέξε πρώτα το ingest. Για το συνθετικό παράδειγμα, ξεκίνα με: docker compose --env-file .env.example up --build"
          : "Δεν υπάρχουν ακόμα κανονικοποιημένα δεδομένα."}
      </p>
    );
  }

  const total = footprint.split.train + footprint.split.held_out;
  return (
    <>
      <h2>Digital footprint</h2>
      <p className="hint">
        {footprint.data_source === "demo"
          ? "Επινοημένος άνθρωπος, από τον φάκελο demo/ του repo. Τα ίδια βήματα τρέχουν στα πραγματικά δεδομένα."
          : "Τα δικά σου δεδομένα, από το DATA_DIR."}{" "}
        Μια συζήτηση μπαίνει μόνο αν έχουν συναινέσει όλοι όσοι γράφουν σε αυτήν.
      </p>
      <div className="stats">
        {Object.entries(footprint.sources).map(([source, counts]) => {
          const rejected = Number(counts.rejected_no_consent ?? 0);
          return (
            <div className="card" key={source}>
              <div className="stat-label">{SOURCES[source]?.label ?? source}</div>
              <div className="stat-number">{counts.kept ?? 0}</div>
              <div className="stat-label">
                {SOURCES[source]?.unit ?? "συζητήσεις"} · {counts.messages ?? 0} μηνύματα
              </div>
              {rejected > 0 && (
                <div className="stat-rejected">{rejected} απορρίφθηκαν: άτομο εκτός λίστας συναίνεσης</div>
              )}
            </div>
          );
        })}
      </div>
      <div className="card">
        <h3>Split: ορίζεται μία φορά</h3>
        <p className="hint" style={{ margin: 0 }}>
          Από τα {total} μηνύματα, τα {footprint.split.train} είναι για εκμάθηση. Τα υπόλοιπα{" "}
          {footprint.split.held_out}, το τέλος κάθε διαλόγου, κρατιούνται στην άκρη: το twin δεν τα έχει δει
          ποτέ, και με αυτά μετράμε πόσο πιστά απαντά.
        </p>
      </div>
    </>
  );
}
