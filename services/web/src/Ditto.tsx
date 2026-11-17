// Ditto, the Pokémon that copies whatever it sees: where the project's name came from.
// A fan homage; not affiliated with Nintendo, Creatures, GAME FREAK or The Pokémon Company.
// The 3D one that turns into the twin is in dittoBlob.ts; this is the small flat one (typing,
// end of step 0), drawn from the same traced shape (dittoShape.ts) and lit the same way.

import { useId } from "react";

import { EYE_RADIUS, EYES, MOUTH, OUTLINE } from "./dittoShape";

export type DittoMood = "idle" | "wobble" | "transform";

// Shape units (half-widths, y up) to the picture's 120 x 104 box.
const at = ([x, y]: readonly [number, number]) => [60 + x * 52, 54 - y * 52] as const;
const pair = ([x, y]: readonly [number, number]) => `${x.toFixed(1)} ${y.toFixed(1)}`;

// The traced points joined by a smooth closed curve (Catmull-Rom, written as Bézier segments).
function smoothPath(points: readonly (readonly [number, number])[]): string {
  const p = points.map(at);
  const n = p.length;
  let path = `M${pair(p[0])}`;
  for (let i = 0; i < n; i++) {
    const [a, b, c, d] = [p[(i - 1 + n) % n], p[i], p[(i + 1) % n], p[(i + 2) % n]];
    const first = [b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6] as const;
    const second = [c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6] as const;
    path += ` C${pair(first)} ${pair(second)} ${pair(c)}`;
  }
  return `${path} Z`;
}

const BODY = smoothPath(OUTLINE);

// The mouth's slit: along its top edge and back along its bottom edge.
const MOUTH_PATH = (() => {
  const [lx, ly] = MOUTH.left;
  const [rx, ry] = MOUTH.right;
  const span = Math.hypot(rx - lx, ry - ly);
  const [ax, ay] = [(rx - lx) / span, (ry - ly) / span];
  const point = (u: number, offset: number) => at([lx + ax * span * u - ay * offset, ly + ay * span * u + ax * offset]);
  const marks = MOUTH.top.map((_, k) => 0.05 + (0.9 * k) / 8);
  const top = marks.map((u, k) => point(u, MOUTH.top[k]));
  const bottom = marks.map((u, k) => point(u, MOUTH.bottom[k])).reverse();
  return `M${pair(at(MOUTH.left))} ${[...top, at(MOUTH.right), ...bottom].map((q) => `L${pair(q)}`).join(" ")} Z`;
})();

// A big, soft Ditto behind the page: the silhouette of the team's own model, blurred and
// faintly lit, as one still image the browser draws once.
export const DITTO_BACKDROP = (() => {
  const eyes = EYES.map((eye) => {
    const [x, y] = at(eye);
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3"/>`;
  }).join("");
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-30 -30 180 164">` +
    `<defs><radialGradient id="g" cx="38%" cy="30%" r="80%">` +
    `<stop offset="0" stop-color="#ece2f8"/><stop offset=".55" stop-color="#b79ce0"/>` +
    `<stop offset="1" stop-color="#7d62b3"/></radialGradient>` +
    `<filter id="soft" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2.2"/></filter>` +
    `<filter id="softer" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="0.9"/></filter>` +
    `</defs><path d="${BODY}" fill="url(#g)" filter="url(#soft)"/>` +
    `<g fill="#1d1424" opacity=".6" filter="url(#softer)">${eyes}<path d="${MOUTH_PATH}"/></g></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
})();

// The logo: the person (a sand circle) and Ditto taking their place beside them.
export function DittoLogo({ height = 30 }: { height?: number }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className="logo" width={(height * 40) / 30} height={height} viewBox="0 0 40 30" aria-hidden="true">
      <defs>
        <radialGradient id={`${id}-body`} cx="34%" cy="30%" r="85%">
          <stop offset="0%" stopColor="#e6dbf5" />
          <stop offset="55%" stopColor="#c8b3e6" />
          <stop offset="100%" stopColor="#8f77bd" />
        </radialGradient>
      </defs>
      <circle className="logo-person" cx="13" cy="15" r="11" fill="none" stroke="var(--sand)" strokeWidth="1.6" />
      <svg className="logo-ditto" x="13" y="4" width="26" height="23" viewBox="0 0 120 104" overflow="visible">
        <g className="logo-ditto-body">
          <path d={BODY} fill={`url(#${id}-body)`} />
          <path d={MOUTH_PATH} fill="#1d1424" />
          {EYES.map((eye) => {
            const [x, y] = at(eye);
            return <circle key={x} cx={x} cy={y} r={2.6} fill="#1d1424" />;
          })}
        </g>
      </svg>
    </svg>
  );
}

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
        <radialGradient id={`${id}-body`} cx="34%" cy="30%" r="85%">
          <stop offset="0%" stopColor="#e6dbf5" />
          <stop offset="55%" stopColor="#c8b3e6" />
          <stop offset="100%" stopColor="#8f77bd" />
        </radialGradient>
        <radialGradient id={`${id}-shadow`} cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#0c0814" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#0c0814" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="60" cy="98" rx="50" ry="5" fill={`url(#${id}-shadow)`} />
      <path d={BODY} fill={`url(#${id}-body)`} />
      <path d={MOUTH_PATH} fill="#e45f5c" stroke="#1d1424" strokeWidth="1.1" strokeLinejoin="round" />
      {EYES.map((eye) => {
        const [x, y] = at(eye);
        return <circle key={x} cx={x} cy={y} r={Math.max(1.6, EYE_RADIUS * 52 * 1.3)} fill="#1d1424" />;
      })}
    </svg>
  );
}
