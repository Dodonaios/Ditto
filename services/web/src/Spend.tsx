// What the LLM really cost so far: counted from the tokens the provider reported for each
// call, not estimated. Shown only once something has been counted.
import { useEffect, useState } from "react";

import { type SpendResponse, getJson } from "./api";

const dollars = (usd: number) =>
  usd < 0.01 ? "< 0,01 $" : `${usd.toLocaleString("el-GR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

export function Spend({ refresh = 0 }: { refresh?: number }) {
  const [found, setFound] = useState<SpendResponse | null>(null);
  useEffect(() => {
    getJson<SpendResponse>("/api/spend")
      .then(setFound)
      .catch(() => setFound(null));
  }, [refresh]);

  if (!found || found.calls === 0) return null;
  const since = found.since
    ? new Date(found.since).toLocaleDateString("el-GR", { day: "numeric", month: "short" })
    : null;
  return (
    <p className="hint spend">
      Κόστος LLM ως τώρα: <strong>{dollars(found.usd)}</strong> σε {found.calls}{" "}
      {found.calls === 1 ? "κλήση" : "κλήσεις"}
      {since && `, από τις ${since}`}. Μετρημένο από τα tokens που δήλωσε ο provider
      {found.unpriced_calls > 0 && ` (${found.unpriced_calls} κλήσεις χωρίς γνωστή τιμή δεν μετρήθηκαν σε $)`}.
    </p>
  );
}
