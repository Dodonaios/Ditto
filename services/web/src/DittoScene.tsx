// The 3D Ditto on its own, before it has anyone to copy: in the person's card while there is
// no face yet. The same body and light as the one that turns into the twin (dittoBlob.ts),
// with fewer points, since it is small.
import { useEffect, useRef } from "react";
import * as THREE from "three";

import { createDitto } from "./dittoBlob";
import { pixelRatio, startLoop } from "./renderLoop";

const HALF = 0.75; // Ditto's half-width in the scene; the camera shows -1..1

export function DittoScene({ size }: { size: number }) {
  const holder = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = holder.current;
    if (!element) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(pixelRatio());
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
      0.5,
    );
    // It turns about the point it stands on, not about its middle.
    const floor = -0.84 * HALF * 1.14; // where dittoBlob.ts puts its shadow
    const stand = new THREE.Group();
    stand.position.y = floor;
    ditto.group.position.y = -floor;
    stand.add(ditto.group);
    scene.add(stand);
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    const start = performance.now();
    const draw = (now: number) => {
      const t = (now - start) / 1000;
      ditto.update(still ? 0 : t * 0.55, 0, still ? 0 : 1);
      stand.rotation.y = still ? 0.25 : 0.3 * Math.sin(t * 0.5);
      stand.rotation.x = 0.12;
      renderer.render(scene, camera);
    };
    draw(start);
    const stop = still ? () => {} : startLoop(element, draw);

    return () => {
      stop();
      ditto.dispose();
      blank.dispose();
      renderer.dispose();
      element.removeChild(renderer.domElement);
    };
  }, [size]);

  return <div className="ditto-scene" ref={holder} style={{ width: size, height: size }} role="img" aria-label="Ditto" />;
}
