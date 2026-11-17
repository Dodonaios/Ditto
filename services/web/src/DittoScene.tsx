// The 3D Ditto on its own, before it has anyone to copy: in the person's card while there is
// no face yet, and in the drop zone of step 0, where it gulps the exports dropped on it.
// The same body and light as the one that turns into the twin (dittoBlob.ts), never changing.
import { useEffect, useRef } from "react";
import * as THREE from "three";

import { createDitto } from "./dittoBlob";

const HALF = 0.75; // Ditto's half-width in the scene; the camera shows -1..1
const GULP_S = 0.9;

export function DittoScene({
  size,
  gulp = 0,
  eager = false,
}: {
  size: number;
  gulp?: number; // changes each time something is dropped on it
  eager?: boolean; // something is being dragged over it
}) {
  const holder = useRef<HTMLDivElement>(null);
  const eagerRef = useRef(eager);
  eagerRef.current = eager;
  const gulpAt = useRef<number | null>(null);
  const clock = useRef(0);

  useEffect(() => {
    if (gulp > 0) gulpAt.current = clock.current;
  }, [gulp]);

  useEffect(() => {
    const element = holder.current;
    if (!element) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(size, size);
    element.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 20);
    camera.position.set(0, 0, 4.2);

    // Nothing to become: a one-pixel image and a flat target it never moves towards.
    const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
    blank.needsUpdate = true;
    const ditto = createDitto(
      { centre: new THREE.Vector3(0, -0.04, 0), halfWidth: HALF, halfHeight: HALF, depthAt: () => 0, backZ: 0 },
      blank,
    );
    // It squashes and turns about the point it stands on, not about its middle.
    const floor = -0.84 * HALF * 1.14; // where dittoBlob.ts puts its shadow
    const stand = new THREE.Group();
    stand.position.y = floor;
    ditto.group.position.y = -floor;
    stand.add(ditto.group);
    scene.add(stand);
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    let frame = 0;
    let excitement = 1;
    let beat = 0; // the wobble's own clock, faster while something hovers over it
    let last = performance.now();
    const start = last;
    const animate = () => {
      const now = performance.now();
      const t = (now - start) / 1000;
      beat += ((now - last) / 1000) * (0.55 + 0.45 * excitement);
      last = now;
      clock.current = t;
      excitement += ((eagerRef.current ? 1.8 : 1) - excitement) * 0.08;
      // A big squash after each gulp, settling in under a second.
      const since = gulpAt.current === null ? Infinity : t - gulpAt.current;
      const gulping = since < GULP_S ? Math.exp(-4 * since) * Math.sin((since / GULP_S) * Math.PI * 4) : 0;
      ditto.update(still ? 0 : beat, 0, still ? 0 : excitement);
      stand.scale.set(1 + 0.12 * gulping, 1 - 0.16 * gulping, 1);
      stand.rotation.y = still ? 0.25 : 0.3 * Math.sin(t * 0.5);
      stand.rotation.x = 0.12;
      renderer.render(scene, camera);
      frame = requestAnimationFrame(animate);
    };
    animate();

    return () => {
      cancelAnimationFrame(frame);
      ditto.dispose();
      blank.dispose();
      renderer.dispose();
      element.removeChild(renderer.domElement);
    };
  }, [size]);

  return <div className="ditto-scene" ref={holder} style={{ width: size, height: size }} role="img" aria-label="Ditto" />;
}
