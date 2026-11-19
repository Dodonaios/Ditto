import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";

import { type FaceInfo, getJson } from "./api";
import { createDitto, faceDepth } from "./dittoBlob";
import {
  applyLook,
  type EyeUniforms,
  eyeMotion,
  eyeUniforms,
  findEyes,
  followPointer,
  type Look,
  withEyes,
} from "./faceEyes";
import { FACE_TRIANGLES } from "./faceMesh";
import { FACE_OVAL } from "./faceParts";
import { createLivePhoto } from "./livePhoto";
import { pixelRatio, startLoop } from "./renderLoop";

// How opaque the face is, by how many triangles a point is from the outline: it fades into
// the card over the last two rings, so no line shows where they meet when the head turns.
const EDGE_ALPHA = [0, 0.55, 0.88];

// The same lighting everywhere the face looks straight ahead: there, ambient plus key make
// exactly the photo. Turned away from the key light it darkens only a little: the photo has its
// own shadows already, and a strong light would add a second set.
const AMBIENT = 0.9;
const KEY = 0.1;
// How much of the face's measured depth the mask keeps: all of it made a rubber mask.
const DEPTH = 0.7;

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

const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

// A slow drift that never repeats: two waves whose lengths do not divide each other.
const sway = (t: number, amount: number, f1: number, f2: number, phase: number) =>
  amount * (0.62 * Math.sin(t * f1 + phase) + 0.38 * Math.sin(t * f2 + phase * 1.7));

// Which view of the face: the 3D mask, or the living photo (livePhoto.ts). Kept in this browser.
type View = "mask" | "photo";
const VIEW_KEY = "ditto.faceView";
function savedView(): View {
  try {
    return window.localStorage.getItem(VIEW_KEY) === "photo" ? "photo" : "mask";
  } catch {
    return "mask";
  }
}

// How the twin appears: Ditto wobbles, then transforms into the face (see dittoBlob.ts).
type Phase = "ditto" | "transform" | "face";
const WOBBLE_MS = 1300;
const TRANSFORM_MS = 1500;

// The person's face in 3D: their portrait laid on the 478 points found in it.
// Lit softly, so its depth shows as the head turns; its edges fade into the portrait behind.
// The head drifts a little and turns a touch towards the cursor; the eyes glance and blink
// (faceEyes.ts). The twin has no voice, so the mouth stays still.
// A mask, not a photorealistic head, and always labelled as an AI twin.
function createMask(
  points: [number, number, number][],
  texture: THREE.Texture,
  maskUrl: string | undefined,
  eyes: EyeUniforms,
  morphStart: { current: number | null },
) {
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
    base[i * 3 + 2] = -z * 2 * DEPTH;
  });
  const uvs = new Float32Array(points.length * 2);
  points.forEach(([x, y], i) => {
    uvs[i * 2] = x;
    uvs[i * 2 + 1] = 1 - y;
  });

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(base, 3));
  geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geometry.setIndex([...FACE_TRIANGLES]);
  geometry.setAttribute("color", new THREE.BufferAttribute(edgeAlpha(points.length, FACE_TRIANGLES), 4));
  geometry.computeVertexNormals();
  const material = withEyes(
    new THREE.MeshLambertMaterial({
      map: texture,
      side: THREE.DoubleSide,
      vertexColors: true,
      transparent: true,
    }),
    eyes,
  );
  const mesh = new THREE.Mesh(geometry, material);
  mesh.visible = false;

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
  mesh.position.set(-centre.x, -centre.y, -centre.z - 0.3);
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
  if (maskUrl) {
    const cut = new Image();
    cut.onload = () => {
      if (gone) return;
      paint.drawImage(cut, 0, 0, 256, 256);
      paint.globalCompositeOperation = "multiply";
      drawFade();
      paint.globalCompositeOperation = "source-over";
      fadeTexture.needsUpdate = true;
    };
    cut.src = maskUrl;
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
  const follow = { x: 0, y: 0 };
  return {
    scene,
    camera,
    live: () => mesh.visible,
    changing: () => morphStart.current !== null && performance.now() - morphStart.current < TRANSFORM_MS + 100,
    update(t: number, dt: number, look: Look, quiet: boolean) {
      // Before: Ditto wobbles. Then it becomes the face; the portrait card comes up behind it,
      // and the live face takes over only once the change is complete.
      const begun = morphStart.current;
      const progress = begun === null ? 0 : Math.min(1, (performance.now() - begun) / TRANSFORM_MS);
      ditto.update(quiet ? 0 : t, smoothstep(0, 1, progress), begun === null && !quiet ? 1 : 0);
      mesh.visible = progress >= 1;
      cardMaterial.opacity = smoothstep(0.45, 1, progress);
      if (quiet) return;

      // A slow drift that never quite repeats, and a turn towards the cursor while it moves.
      const k = 1 - Math.exp(-dt * 2);
      follow.x += ((look.active ? look.x : 0) - follow.x) * k;
      follow.y += ((look.active ? look.y : 0) - follow.y) * k;
      head.rotation.y = sway(t, 0.055, 0.21, 0.347, 0) + follow.x * 0.06;
      head.rotation.x = sway(t, 0.02, 0.27, 0.443, 1.1) - follow.y * 0.035;
      head.rotation.z = sway(t, 0.008, 0.16, 0.29, 2.3);
      // A breath: barely there, but a face that never moves at all looks like a picture.
      head.position.y = 0.004 * Math.sin(t * 1.3);
    },
    dispose() {
      gone = true;
      geometry.dispose();
      material.dispose();
      cardMaterial.dispose();
      fadeTexture.dispose();
      ditto.dispose();
    },
  };
}

// The person's face, in the view the visitor picks: the 3D mask or the living photo.
export function Face() {
  const [face, setFace] = useState<FaceInfo | null>(null);
  const [phase, setPhase] = useState<Phase>("ditto");
  const [view, setView] = useState<View>(savedView);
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

  // Ditto changes into the mask; the photo is simply there.
  useEffect(() => {
    if (face?.available && view === "mask") return play();
  }, [face, view, play]);

  const choose = (next: View) => {
    setView(next);
    try {
      window.localStorage.setItem(VIEW_KEY, next);
    } catch {
      // Not kept: this browser stores nothing for the page.
    }
  };

  useEffect(() => {
    const element = holder.current;
    if (!face?.available || !element) return;
    const points = face.landmarks;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(pixelRatio());
    const size = element.clientWidth;
    renderer.setSize(size, size);
    element.appendChild(renderer.domElement);

    let gone = false;
    const eyes = eyeUniforms();
    const texture = new THREE.TextureLoader().load(face.portrait, (loaded) => {
      if (!gone) findEyes(loaded.image as HTMLImageElement, points, eyes);
    });
    texture.colorSpace = THREE.SRGBColorSpace;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const stage =
      view === "photo"
        ? createLivePhoto(points, texture, face.mask, eyes)
        : createMask(points, texture, face.mask, eyes, morphStart);
    const pointer = followPointer(element);
    const motion = eyeMotion();

    const start = performance.now();
    let last = start;
    const draw = (now: number) => {
      const t = (now - start) / 1000;
      const dt = Math.min(0.1, Math.max(0, now - last) / 1000);
      last = now;
      const look = pointer.look();
      // The eyes live once the face is there. With reduced motion the head and the view keep
      // still, but the eyes still glance and blink: small, and what makes a face look alive.
      const eye = stage.live() ? motion.update(t, look) : { x: 0, y: 0, blink: 0 };
      applyLook(eyes, eye.x, eye.y, eye.blink);
      stage.update(t, dt, look, still);
      renderer.render(stage.scene, stage.camera);
    };
    draw(start);
    // Every frame while something moves fast (a change, a blink, a glance); about half as
    // often while it only drifts.
    const fast = () => stage.changing() || motion.busy((performance.now() - start) / 1000);
    const stop = startLoop(element, draw, fast);

    return () => {
      gone = true;
      stop();
      pointer.stop();
      stage.dispose();
      eyes.eyeMap.value.dispose();
      texture.dispose();
      renderer.dispose();
      element.removeChild(renderer.domElement);
    };
  }, [face, view]);

  if (!face?.available) return null;
  const replay = view === "mask" && phase === "face";
  return (
    <div
      className={view === "mask" ? "face" : "face face-photo"}
      onClick={() => replay && play()}
      title={view === "mask" ? "Πάτα για να το ξαναδείς" : undefined}
    >
      <div className="face-canvas" ref={holder} key={view} />
      <span className="face-badge">AI twin</span>
      <div className="face-views" role="group" aria-label="Όψη προσώπου" onClick={(event) => event.stopPropagation()}>
        {(
          [
            ["mask", "3D"],
            ["photo", "Φωτογραφία"],
          ] as const
        ).map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => choose(id)}>
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
