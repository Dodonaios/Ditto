// How the page's 3D scenes are drawn without weighing on a slow or busy computer:
// only while they are on screen, at about 30 frames a second while nothing moves fast,
// and at no more than 1.5 pixels per CSS pixel.

export const pixelRatio = () => Math.min(window.devicePixelRatio || 1, 1.5);

const CALM_MS = 30; // between frames while nothing moves fast

export function startLoop(element: HTMLElement, draw: (now: number) => void, fast: () => boolean = () => false) {
  let onScreen = true;
  let last = -Infinity;
  const watcher = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
  });
  watcher.observe(element);
  const tick = (now: number) => {
    frame = requestAnimationFrame(tick);
    if (!onScreen || (!fast() && now - last < CALM_MS)) return;
    last = now;
    draw(now);
  };
  let frame = requestAnimationFrame(tick);
  return () => {
    cancelAnimationFrame(frame);
    watcher.disconnect();
  };
}
