import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";

import { type FaceInfo, getJson } from "./api";
import { createDitto, faceDepth } from "./dittoBlob";
import { FACE_TRIANGLES } from "./faceMesh";
import { pixelRatio, startLoop } from "./renderLoop";

// The outline of the face in MediaPipe's mesh: where the face meets the portrait card behind.
const FACE_OVAL = [
  10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
  152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]; // prettier-ignore
// How opaque the face is, by how many triangles a point is from the outline: it fades into
// the card over the last two rings, so no line shows where they meet when the head turns.
const EDGE_ALPHA = [0, 0.55, 0.88];

// The same lighting everywhere the face looks straight ahead: there, ambient plus key make
// exactly the photo. Turned away from the key light it darkens a little, and the depth shows.
const AMBIENT = 0.82;
const KEY = 0.18;

function edgeAlpha(count: number, triangles: readonly number[]): Float32Array {
  const near: Set<number>[] = Array.from({ length: count }, () => new Set());
  for (let i = 0; i < triangles.length; i += 3) {
    const [a, b, c] = [triangles[i], triangles[i + 1], triangles[i + 2]];
    near[a].add(b).add(c);
    near[b].add(a).add(c);
    near[c].add(a).add(b);
  }
  const ring = new Array<number>(count).fill(Infinity);
  let current = FACE_OVAL.filter((index) => index < count);
  current.forEach((index) => (ring[index] = 0));
  for (let step = 1; step < EDGE_ALPHA.length && current.length > 0; step++) {
    const next: number[] = [];
    for (const index of current) {
      for (const other of near[index]) {
        if (ring[other] === Infinity) {
          ring[other] = step;
          next.push(other);
        }
      }
    }
    current = next;
  }
  // White, so the texture stays as it is; only the alpha changes.
  const colors = new Float32Array(count * 4).fill(1);
  ring.forEach((distance, index) => {
    colors[index * 4 + 3] = distance < EDGE_ALPHA.length ? EDGE_ALPHA[distance] : 1;
  });
  return colors;
}

// Landmark numbers of MediaPipe's face mesh that the animation moves.
// Each upper eyelid point and the lower eyelid point it closes onto.
const EYELIDS: [number, number][] = [
  [159, 145], [158, 153], [160, 144], [161, 163], [157, 154], [246, 7], [173, 155],
  [386, 374], [385, 380], [387, 373], [388, 390], [384, 381], [466, 249], [398, 382],
]; // prettier-ignore

const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

// How the twin appears: Ditto wobbles, then transforms into the face (see dittoBlob.ts).
type Phase = "ditto" | "transform" | "face";
const WOBBLE_MS = 1300;
const TRANSFORM_MS = 1500;

// The person's face in 3D: their portrait laid on the 478 points found in it.
// Lit softly, so its depth shows as the head turns; its edges fade into the portrait behind.
// It blinks, breathes and moves a little. The twin has no voice, so the mouth stays still.
// A mask, not a photorealistic head, and always labelled as an AI twin.
export function Face() {
  const [face, setFace] = useState<FaceInfo | null>(null);
  const [phase, setPhase] = useState<Phase>("ditto");
  const holder = useRef<HTMLDivElement>(null);
  // When the face started to grow out of Ditto; null while Ditto is still itself.
  const morphStart = useRef<number | null>(null);

  // Ditto first, then the transformation, then the face. Click the face to see it again.
  // With reduced motion Ditto stays still before it changes.
  const play = useCallback(() => {
    morphStart.current = null;
    setPhase("ditto");
    const toTransform = window.setTimeout(() => {
      morphStart.current = performance.now();
      setPhase("transform");
    }, WOBBLE_MS);
    const toFace = window.setTimeout(() => setPhase("face"), WOBBLE_MS + TRANSFORM_MS);
    return () => {
      window.clearTimeout(toTransform);
      window.clearTimeout(toFace);
    };
  }, []);

  useEffect(() => {
    getJson<FaceInfo>("/api/face")
      .then(setFace)
      .catch(() => setFace({ available: false }));
  }, []);

  useEffect(() => {
    if (face?.available) return play();
  }, [face, play]);

  useEffect(() => {
    const element = holder.current;
    if (!face?.available || !element) return;
    const points = face.landmarks;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(pixelRatio());
    const size = element.clientWidth;
    renderer.setSize(size, size);
    element.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    // Orthographic: the face and the portrait card behind it line up exactly when the head looks
    // straight ahead. With perspective the nearer face would look bigger and its edges would not
    // meet the card. The head still turns, so its depth still shows.
    const camera = new THREE.OrthographicCamera(-1.045, 1.045, 1.045, -1.045, 0.1, 20);
    camera.position.set(0, 0, 4.2);

    // Image coordinates (0..1, y down, z towards the camera negative) to 3D.
    const base = new Float32Array(points.length * 3);
    points.forEach(([x, y, z], i) => {
      base[i * 3] = (x - 0.5) * 2;
      base[i * 3 + 1] = -(y - 0.5) * 2;
      base[i * 3 + 2] = -z * 2;
    });
    const positions = base.slice();
    const uvs = new Float32Array(points.length * 2);
    points.forEach(([x, y], i) => {
      uvs[i * 2] = x;
      uvs[i * 2 + 1] = 1 - y;
    });

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
    geometry.setIndex([...FACE_TRIANGLES]);
    geometry.setAttribute("color", new THREE.BufferAttribute(edgeAlpha(points.length, FACE_TRIANGLES), 4));
    geometry.computeVertexNormals();
    const texture = new THREE.TextureLoader().load(face.portrait);
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.MeshLambertMaterial({
      map: texture,
      side: THREE.DoubleSide,
      vertexColors: true,
      transparent: true,
    });
    const mesh = new THREE.Mesh(geometry, material);

    // Light in three.js's units: π is the whole photo's brightness on a surface facing it.
    scene.add(new THREE.AmbientLight(0xffffff, Math.PI * AMBIENT));
    const key = new THREE.DirectionalLight(0xffffff, Math.PI * KEY);
    key.position.set(0, 0, 1); // from the camera: straight ahead, the face is the photo
    scene.add(key);

    // The head turns around a point behind the face, as a real head does.
    const centre = new THREE.Vector3();
    geometry.computeBoundingBox();
    geometry.boundingBox!.getCenter(centre);
    const head = new THREE.Group();
    mesh.position.set(-centre.x, -centre.y, -centre.z - 0.35);
    head.add(mesh);

    // The rest of the portrait (hair, ears, neck) on a card just behind the face, moving with
    // it, its edges fading into the dark: the face stands out in 3D, the rest follows.
    const outline = [10, 152, 234, 454].map((i) => base[i * 3 + 2]);
    const fade = document.createElement("canvas");
    fade.width = fade.height = 256;
    const paint = fade.getContext("2d")!;
    // Solid over the whole face, fading only towards the corners: a half-faded card behind the
    // face would look darker than the face and leave a line where they meet.
    const drawFade = () => {
      const gradient = paint.createRadialGradient(128, 124, 96, 128, 128, 132);
      gradient.addColorStop(0, "#fff");
      gradient.addColorStop(1, "#000");
      paint.fillStyle = gradient;
      paint.fillRect(0, 0, 256, 256);
    };
    drawFade();
    const fadeTexture = new THREE.CanvasTexture(fade);
    // With the face step's mask the card keeps only the person (hair, ears, neck), not the wall
    // behind them: the mask, times the fade towards the corners.
    let gone = false;
    if (face.mask) {
      const cut = new Image();
      cut.onload = () => {
        if (gone) return;
        paint.drawImage(cut, 0, 0, 256, 256);
        paint.globalCompositeOperation = "multiply";
        drawFade();
        paint.globalCompositeOperation = "source-over";
        fadeTexture.needsUpdate = true;
      };
      cut.src = face.mask;
    }
    const cardMaterial = new THREE.MeshBasicMaterial({
      map: texture,
      alphaMap: fadeTexture,
      transparent: true,
      depthWrite: false,
    });
    const card = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), cardMaterial);
    card.position.z = Math.min(...outline) - 0.03;
    card.renderOrder = -1;
    // The card belongs to the head, not to the face, so it can appear while Ditto is changing.
    card.position.add(mesh.position);
    head.add(card);
    scene.add(head);

    // Ditto, in the face's own coordinates, so that at the end of its change it lies exactly
    // where the face is, with the face's shape and image.
    const outlineSize = new THREE.Vector3();
    geometry.boundingBox!.getSize(outlineSize);
    const ditto = createDitto(
      {
        centre,
        halfWidth: outlineSize.x / 2,
        halfHeight: outlineSize.y / 2,
        depthAt: faceDepth(base, FACE_TRIANGLES),
        backZ: card.position.z - mesh.position.z + 0.01,
      },
      texture,
    );
    ditto.group.position.copy(mesh.position);
    head.add(ditto.group);
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    let blink = 0;
    let nextBlink = 1.5;
    const start = performance.now();
    const draw = (now: number) => {
      const t = (now - start) / 1000;
      if (t > nextBlink) {
        blink = Math.min(1, (t - nextBlink) / 0.08);
        if (t > nextBlink + 0.18) {
          blink = 0;
          nextBlink = t + 2.5 + Math.random() * 3;
        } else if (t > nextBlink + 0.09) {
          blink = 1 - (t - nextBlink - 0.09) / 0.09;
        }
      }

      positions.set(base);
      for (const [upper, lower] of EYELIDS) {
        for (let k = 0; k < 3; k++) {
          const a = base[upper * 3 + k];
          positions[upper * 3 + k] = a + (base[lower * 3 + k] - a) * 0.9 * blink;
        }
      }
      geometry.attributes.position.needsUpdate = true;

      // Before: Ditto wobbles. Then it becomes the face; the portrait card comes up behind it,
      // and the live face (which blinks) takes over only once the change is complete.
      const begun = morphStart.current;
      const progress = begun === null ? 0 : Math.min(1, (now - begun) / TRANSFORM_MS);
      ditto.update(still ? 0 : t, smoothstep(0, 1, progress), begun === null && !still ? 1 : 0);
      mesh.visible = progress >= 1;
      cardMaterial.opacity = smoothstep(0.45, 1, progress);

      head.rotation.y = 0.16 * Math.sin(t * 0.45);
      head.rotation.x = 0.05 * Math.sin(t * 0.7);
      head.rotation.z = 0.02 * Math.sin(t * 0.3);
      // A breath: barely there, but a face that never moves at all looks like a picture.
      head.position.y = 0.006 * Math.sin(t * 1.25);
      renderer.render(scene, camera);
    };
    draw(start);
    // Every frame while it changes; about half as often while it only moves a little and blinks.
    const changing = () => morphStart.current !== null && performance.now() - morphStart.current < TRANSFORM_MS + 100;
    const stop = startLoop(element, draw, changing);

    return () => {
      gone = true;
      stop();
      geometry.dispose();
      material.dispose();
      cardMaterial.dispose();
      fadeTexture.dispose();
      ditto.dispose();
      texture.dispose();
      renderer.dispose();
      element.removeChild(renderer.domElement);
    };
  }, [face]);

  if (!face?.available) return null;
  return (
    <div className="face" onClick={() => phase === "face" && play()} title="Πάτα για να το ξαναδείς">
      <div className="face-canvas" ref={holder} />
      <span className="face-badge">AI twin</span>
    </div>
  );
}
