import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";

import { type FaceInfo, getJson } from "./api";
import { createDitto, faceDepth } from "./dittoBlob";
import { FACE_TRIANGLES } from "./faceMesh";
import { pixelRatio, startLoop } from "./renderLoop";

// Landmark numbers of MediaPipe's face mesh that the animation moves.
const LOWER_INNER_LIP = 14;
const UPPER_INNER_LIP = 13;
const CHIN = 152;
const CHEEKS = [234, 454];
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
// It blinks, moves a little, and opens its mouth while the twin's messages arrive.
// A mask, not a photorealistic head, and always labelled as an AI twin.
export function Face({ speaking }: { speaking: boolean }) {
  const [face, setFace] = useState<FaceInfo | null>(null);
  const [phase, setPhase] = useState<Phase>("ditto");
  const holder = useRef<HTMLDivElement>(null);
  const speakingRef = useRef(speaking);
  speakingRef.current = speaking;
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
    const texture = new THREE.TextureLoader().load(face.portrait);
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.MeshBasicMaterial({ map: texture, side: THREE.DoubleSide });
    const mesh = new THREE.Mesh(geometry, material);

    // The head turns around a point behind the face, as a real head does.
    const centre = new THREE.Vector3();
    geometry.computeBoundingBox();
    geometry.boundingBox!.getCenter(centre);
    const head = new THREE.Group();
    mesh.position.set(-centre.x, -centre.y, -centre.z - 0.35);
    head.add(mesh);

    // Inside of the mouth: dark, just behind the lips, seen only when it opens.
    const [mx, my] = points[LOWER_INNER_LIP];
    const faceWidth = Math.abs(points[CHEEKS[0]][0] - points[CHEEKS[1]][0]);
    const insideMaterial = new THREE.MeshBasicMaterial({ color: 0x2a1414 });
    const inside = new THREE.Mesh(new THREE.CircleGeometry(faceWidth * 0.32, 24), insideMaterial);
    inside.scale.set(1, 0.7, 1);
    inside.position.set((mx - 0.5) * 2, -(my - 0.5) * 2, base[LOWER_INNER_LIP * 3 + 2] - 0.06);
    mesh.add(inside);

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

    // How much each point follows the jaw: everything below the lips, less towards the cheeks.
    const lipY = points[LOWER_INNER_LIP][1];
    const drop = 0.32 * (points[CHIN][1] - points[UPPER_INNER_LIP][1]);
    const jawWeight = points.map(([x, y]) => {
      const below = smoothstep(lipY - 0.004, lipY + 0.012, y);
      const across = Math.max(0, 1 - ((x - mx) / (0.75 * faceWidth)) ** 2);
      return below * across;
    });

    let open = 0;
    let blink = 0;
    let nextBlink = 1.5;
    const start = performance.now();
    const draw = (now: number) => {
      const t = (now - start) / 1000;
      // Syllable-like opening while speaking, eased back to closed when silent.
      const target = speakingRef.current ? 0.35 + 0.65 * Math.abs(Math.sin(t * 9) * Math.sin(t * 3.7)) : 0;
      open += (target - open) * 0.35;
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
      for (let i = 0; i < jawWeight.length; i++) {
        if (jawWeight[i] > 0) positions[i * 3 + 1] -= 2 * drop * open * jawWeight[i];
      }
      for (const [upper, lower] of EYELIDS) {
        for (let k = 0; k < 3; k++) {
          const a = base[upper * 3 + k];
          positions[upper * 3 + k] = a + (base[lower * 3 + k] - a) * 0.9 * blink;
        }
      }
      geometry.attributes.position.needsUpdate = true;

      // Before: Ditto wobbles. Then it becomes the face; the portrait card comes up behind it,
      // and the live face (which blinks and speaks) takes over only once the change is complete.
      const begun = morphStart.current;
      const progress = begun === null ? 0 : Math.min(1, (now - begun) / TRANSFORM_MS);
      ditto.update(still ? 0 : t, smoothstep(0, 1, progress), begun === null && !still ? 1 : 0);
      mesh.visible = progress >= 1;
      cardMaterial.opacity = smoothstep(0.45, 1, progress);

      head.rotation.y = 0.16 * Math.sin(t * 0.45);
      head.rotation.x = 0.05 * Math.sin(t * 0.7) + (speakingRef.current ? 0.02 * Math.sin(t * 5) : 0);
      head.rotation.z = 0.02 * Math.sin(t * 0.3);
      renderer.render(scene, camera);
    };
    draw(start);
    // Every frame while it speaks or changes; about half as often while it only breathes and blinks.
    const changing = () => morphStart.current !== null && performance.now() - morphStart.current < TRANSFORM_MS + 100;
    const stop = startLoop(element, draw, () => speakingRef.current || changing());

    return () => {
      gone = true;
      stop();
      geometry.dispose();
      material.dispose();
      cardMaterial.dispose();
      insideMaterial.dispose();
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
