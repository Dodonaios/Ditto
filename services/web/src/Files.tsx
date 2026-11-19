// Files: what was uploaded to each twin of the person's own, newest first, with an ✕ on
// each. Deleting one builds that twin's free steps again, so what came from it leaves the
// twin's data and memory; the Persona Model keeps it until it is analysed again.
import { useEffect, useState } from "react";

import { type FileRow, type FilesResponse, getJson, postJson } from "./api";
import { Loading } from "./Loading";

const KINDS: Record<string, string> = {
  whatsapp: "WhatsApp",
  email: "Email",
  instagram: "Instagram",
  facebook: "Facebook",
  documents: "Έγγραφα",
  notes: "Σημειώσεις",
};

function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString("el-GR", { maximumFractionDigits: 1 })} MB`;
}

const day = (iso: string) => new Date(iso).toLocaleString("el-GR", { day: "numeric", month: "short", year: "numeric" });

type BuildStatus = { running: boolean };

export function Files({ active }: { active: string }) {
  const [found, setFound] = useState<FilesResponse | null>(null);
  // One twin at a time: the one open on the page, to start with.
  const [chosen, setChosen] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [asking, setAsking] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const load = () =>
    getJson<FilesResponse>("/api/build/files")
      .then(setFound)
      .catch(() => setFailed(true));
  useEffect(() => {
    void load();
  }, []);

  const keyOf = (row: FileRow) => `${row.twin}/${row.kind}/${row.name}`;
  const nameOf = (id: string) => found?.twins.find((twin) => twin.id === id)?.name ?? id;

  async function remove(row: FileRow) {
    setAsking(null);
    setProblem(null);
    try {
      const done = await postJson<{ deleted: boolean; rebuilding: boolean }>("/api/build/files/delete", {
        twin: row.twin,
        kind: row.kind,
        name: row.name,
        confirm: true,
      });
      await load();
      if (!done.rebuilding) {
        setMessage(`Σβήστηκε το «${row.name}».`);
        return;
      }
      setMessage(`Σβήστηκε το «${row.name}». Ξαναχτίζονται τα δωρεάν βήματα του «${nameOf(row.twin)}»…`);
      for (;;) {
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
        const status = await getJson<BuildStatus>("/api/build/status");
        if (!status.running) break;
      }
      setMessage(
        `Σβήστηκε το «${row.name}», και τα δεδομένα και η μνήμη του «${nameOf(row.twin)}» ξαναχτίστηκαν χωρίς αυτό. ` +
          "Το Persona Model το κρατά μέχρι να ξανατρέξεις την ανάλυση (βήμα Δημιουργία).",
      );
    } catch (error) {
      setProblem(
        error instanceof Error && error.message === "409"
          ? "Τρέχει ένα χτίσιμο: περίμενε να τελειώσει και ξαναδοκίμασε."
          : "Δεν σβήστηκε.",
      );
    }
  }

  if (failed) return <p className="notice">Ο builder δεν απαντά.</p>;
  if (found === null) return <Loading lines={5} />;
  const twin = chosen ?? (found.twins.some((item) => item.id === active) ? active : (found.twins[0]?.id ?? null));
  const rows = found.files.filter((row) => row.twin === twin);
  const total = rows.reduce((sum, row) => sum + row.bytes, 0);
  return (
    <section className="files">
      <h2>Αρχεία</h2>
      <p className="hint">
        Ό,τι ανέβασες σε ένα twin, το νεότερο πρώτο. Με το ✕ σβήνεις ένα αρχείο (ή ένα zip, όπως ανοίχτηκε). Μετά τα
        δωρεάν βήματα ξαναχτίζονται μόνα τους, για να φύγει από τα δεδομένα και τη μνήμη του twin. Ο Άρης έρχεται από το
        repo και δεν αλλάζει από εδώ.
      </p>
      {found.twins.length === 0 ? (
        <p className="notice">Δεν έχεις ακόμα δικό σου twin με αρχεία.</p>
      ) : (
        <label className="twin-pick">
          <span className="hint" style={{ margin: 0 }}>
            Twin
          </span>
          <select
            value={twin ?? ""}
            onChange={(event) => {
              setChosen(event.target.value);
              setAsking(null);
              setMessage(null);
            }}
            aria-label="Ποιου twin τα αρχεία"
          >
            {found.twins.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {message && <p className="notice good">{message}</p>}
      {problem && <p className="notice">{problem}</p>}
      {twin === null ? null : rows.length === 0 ? (
        <p className="notice">Δεν έχεις ανεβάσει ακόμα αρχεία σε αυτό το twin.</p>
      ) : (
        <div className="card">
          <p className="hint" style={{ marginTop: 0 }}>
            {rows.length} {rows.length === 1 ? "ανέβασμα" : "ανεβάσματα"}, {size(total)}.
          </p>
          <div className="analytics-scroll">
            <table className="analytics-table files-table">
              <thead>
                <tr>
                  <th>Αρχείο</th>
                  <th>Είδος</th>
                  <th>Μέγεθος</th>
                  <th>Ανέβηκε</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={keyOf(row)}>
                    <td className="file-name" title={row.name}>
                      {row.name}
                      {row.files > 1 && <span className="file-count"> · {row.files} αρχεία</span>}
                    </td>
                    <td>{KINDS[row.kind] ?? row.kind}</td>
                    <td className="num">{size(row.bytes)}</td>
                    <td>{day(row.modified)}</td>
                    <td className="file-actions">
                      {asking === keyOf(row) ? (
                        <span className="file-ask">
                          <button className="link danger" onClick={() => void remove(row)}>
                            Σβήσ' το
                          </button>
                          <button className="link" onClick={() => setAsking(null)}>
                            Όχι
                          </button>
                        </span>
                      ) : (
                        <button
                          className="file-x"
                          onClick={() => setAsking(keyOf(row))}
                          aria-label={`Διαγραφή του ${row.name}`}
                        >
                          ✕
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
