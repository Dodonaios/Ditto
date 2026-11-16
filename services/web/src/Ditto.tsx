// Ditto, the Pokémon that copies whatever it sees: where the project's name came from.
// A fan homage, drawn here by hand; not affiliated with Nintendo, Creatures, GAME FREAK
// or The Pokémon Company. Everything about it lives in this file and in .ditto rules
// of styles.css, so it can be changed or taken out in one place.

export type DittoMood = "idle" | "wobble" | "transform";

export function Ditto({ size = 120, mood = "idle" }: { size?: number; mood?: DittoMood }) {
  return (
    <svg
      className={`ditto ditto-${mood}`}
      width={size}
      height={size * 0.75}
      viewBox="0 0 120 90"
      role="img"
      aria-label="Ditto"
    >
      <path
        d="M14 72 C3 67 5 51 14 47 C10 33 22 21 36 25 C42 12 58 10 66 20 C76 12 96 16 98 30 C112 30 118 46 108 56 C116 64 112 79 100 79 C92 85 82 81 76 79 C66 85 52 85 44 79 C34 83 22 81 14 72 Z"
        fill="var(--ditto)"
        stroke="var(--ditto-edge)"
        strokeWidth="1.5"
      />
      <circle cx="49" cy="47" r="2.6" fill="var(--ditto-ink)" />
      <circle cx="71" cy="45" r="2.6" fill="var(--ditto-ink)" />
      <path d="M51 58 Q61 64 71 57" stroke="var(--ditto-ink)" strokeWidth="2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
