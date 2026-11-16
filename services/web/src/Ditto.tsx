// Ditto, the Pokémon that copies whatever it sees: where the project's name came from.
// A fan homage, drawn here by hand; not affiliated with Nintendo, Creatures, GAME FREAK
// or The Pokémon Company. The 3D one that turns into the twin is in dittoBlob.ts; this is the
// small flat one (typing, end of step 0), with the same outline and the same light.

import { useId } from "react";

export type DittoMood = "idle" | "wobble" | "transform";

// Clockwise from the left of the base: the left foot, the waist, the raised arm, the wavy top,
// the shoulder, the right hand, the right foot, and back along the flat base.
const OUTLINE =
  "M14 92 C6 92 5 82 13 78 C15 70 17 62 20 56 C14 48 10 30 16 16 C20 6 32 4 34 14 " +
  "C35 20 36 26 40 28 C46 18 60 14 68 22 C72 18 82 16 88 24 C93 30 94 38 96 42 " +
  "C104 40 112 48 108 58 C106 64 102 68 102 72 C108 80 110 90 100 93 C80 97 40 97 14 92 Z";

export function Ditto({ size = 120, mood = "idle" }: { size?: number; mood?: DittoMood }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg
      className={`ditto ditto-${mood}`}
      width={size}
      height={size * 0.87}
      viewBox="0 0 120 104"
      role="img"
      aria-label="Ditto"
    >
      <defs>
        <radialGradient id={`${id}-body`} cx="38%" cy="28%" r="80%">
          <stop offset="0%" stopColor="#f1e0f8" />
          <stop offset="45%" stopColor="#c9a3de" />
          <stop offset="100%" stopColor="#6e3f93" />
        </radialGradient>
        <radialGradient id={`${id}-gloss`} cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#ffffff" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${id}-shadow`} cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#0c0814" stopOpacity="0.6" />
          <stop offset="100%" stopColor="#0c0814" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="58" cy="96" rx="50" ry="6" fill={`url(#${id}-shadow)`} />
      <path d={OUTLINE} fill={`url(#${id}-body)`} stroke="#a27cbc" strokeWidth="0.8" />
      <ellipse cx="44" cy="30" rx="16" ry="8" fill={`url(#${id}-gloss)`} transform="rotate(-18 44 30)" />
      <ellipse cx="50" cy="44" rx="2.1" ry="2.9" fill="#140c18" />
      <ellipse cx="74" cy="43" rx="2.1" ry="2.9" fill="#140c18" />
      <path d="M42 54 Q61 57.5 82 52" stroke="#140c18" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    </svg>
  );
}
