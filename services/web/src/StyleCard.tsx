// The style fingerprint of the twin shown: how the person writes to each person, measured
// from their own messages. Numbers only, beside the person's card.
import { useEffect, useState } from "react";

import { type StyleResponse, getCached } from "./api";

const percent = (value: number) => `${Math.round(value * 100)}%`;

export function StyleCard({ fallback }: { fallback: React.ReactNode }) {
  const [found, setFound] = useState<StyleResponse | null>(null);
  useEffect(() => {
    getCached<StyleResponse>("/api/style")
      .then(setFound)
      .catch(() => setFound({ available: false }));
  }, []);

  if (!found || !found.available || found.people.length === 0) return <>{fallback}</>;
  const people = found.people.slice(0, 5);
  return (
    <div className="card style-card">
      <h3>Αποτύπωμα ύφους</h3>
      <p className="hint" style={{ marginBottom: 10 }}>
        Μετρημένο από τα μηνύματά του, για κάθε άνθρωπο που γράφει.
      </p>
      <table className="style-table">
        <thead>
          <tr>
            <th />
            <th>greeklish</th>
            <th>λέξεις</th>
            <th>ριπές</th>
            <th>κεφαλαία</th>
          </tr>
        </thead>
        <tbody>
          {people.map((row) => (
            <tr key={row.id}>
              <td className="style-who">{row.name}</td>
              <td>
                <span className="mini-bar inline">
                  <i className="violet" style={{ width: percent(row.greeklish) }} />
                </span>
                {percent(row.greeklish)}
              </td>
              <td>{row.words.toFixed(0)}</td>
              <td>{row.burst.toFixed(1)}</td>
              <td>{percent(row.capitals)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {found.overall && (
        <p className="hint" style={{ margin: "8px 0 0" }}>
          emoji: {found.overall.emoji === 0 ? "ποτέ" : percent(found.overall.emoji) + " των μηνυμάτων"}
        </p>
      )}
    </div>
  );
}
