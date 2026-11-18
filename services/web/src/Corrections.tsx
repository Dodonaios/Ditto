// The corrections kept for the twin shown: how the person would really have answered.
// The twin sees them first when a message like one of these comes. Each one can be deleted.
import { useEffect, useState } from "react";

import { type CorrectionsResponse, MESSAGE_BREAK, getJson } from "./api";

export function Corrections({ refresh }: { refresh: number }) {
  const [found, setFound] = useState<CorrectionsResponse | null>(null);

  const load = () =>
    getJson<CorrectionsResponse>("/api/corrections")
      .then(setFound)
      .catch(() => setFound({ available: false }));
  useEffect(() => {
    void load();
  }, [refresh]);

  if (!found || !found.available || found.items.length === 0) return null;
  const remove = async (id: string) => {
    await fetch(`/api/corrections/${encodeURIComponent(id)}`, { method: "DELETE" });
    await load();
  };
  return (
    <details className="card corrections">
      <summary>Οι διορθώσεις σου ({found.items.length}): το twin τις βλέπει πρώτες, σε μηνύματα που μοιάζουν</summary>
      {found.items.map((item) => (
        <div className="correction" key={item.id}>
          <div className="correction-them">
            {item.name ?? "κάποιος άγνωστος"}: {item.message.split(MESSAGE_BREAK).join(" / ")}
          </div>
          <div className="correction-said">{item.corrected.join(" / ")}</div>
          <button className="link danger" onClick={() => void remove(item.id)}>
            Σβήσε
          </button>
        </div>
      ))}
    </details>
  );
}
