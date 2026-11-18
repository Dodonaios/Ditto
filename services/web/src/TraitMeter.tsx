// A Big Five level as three segments, filled up to it: low, medium, high. One hue, for
// how much; "unknown" fills none and says so in words, so nothing rests on colour alone.
import { CERTAINTY_NAMES, LEVEL_NAMES } from "./api";

const FILLED: Record<string, number> = { low: 1, medium: 2, high: 3, unknown: 0 };

export function TraitMeter({ level, certainty, statement }: { level: string; certainty?: string; statement?: string }) {
  const filled = FILLED[level] ?? 0;
  const title = [
    LEVEL_NAMES[level] ?? level,
    certainty && level !== "unknown" ? `βεβαιότητα ${CERTAINTY_NAMES[certainty] ?? certainty}` : null,
    statement || null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <span className={`trait-meter ${level}`} title={title}>
      <span className="trait-meter-bars" aria-hidden="true">
        {[1, 2, 3].map((step) => (
          <i key={step} className={step <= filled ? "on" : ""} />
        ))}
      </span>
      <span className="trait-meter-word">{LEVEL_NAMES[level] ?? level}</span>
    </span>
  );
}
