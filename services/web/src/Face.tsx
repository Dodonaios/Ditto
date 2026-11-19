import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";

import { type FaceInfo, getJson } from "./api";
import { createDitto, faceDepth } from "./dittoBlob";
import { applyLook, type EyeUniforms, eyeMotion, eyeUniforms, findEyes, followPointer, withEyes } from "./faceEyes";
import { FACE_TRIANGLES } from "./faceMesh";
import { FACE_OVAL } from "./faceParts";
import { FACE_CHANGED, PhotoChoice } from "./PhotoChoice";
import { pixelRatio, startLoop } from "./renderLoop";

// The same lighting everywhere the head looks straight ahead: there, ambient plus key make
// exactly the photo. Turned away from the key light it darkens only a little: the photo has its
// own shadows already, and a strong light would add a second set.
const AMBIENT = 0.9;
const KEY = 0.1;

const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

// A slow drift that never repeats: two waves whose lengths do not divide each other.
const sway = (t: number, amount: number, f1: number, f2: number, phase: number) =>
  amount * (0.62 * Math.sin(t * f1 + phase) + 0.38 * Math.sin(t * f2 + phase * 1.7));

// Whether the eyes follow the cursor: a switch on the face, off at first, kept in this browser.
const FOLLOW_KEY = "ditto.faceFollowsCursor";
function savedFollow(): boolean {
  try {
    return window.localStorage.getItem(FOLLOW_KEY) === "on";
  } catch {
    return false;
  }
}

// How the twin appears: Ditto wobbles, then transforms into the face (see dittoBlob.ts).
type Phase = "ditto" | "transform" | "face";
const WOBBLE_MS = 1300;
const TRANSFORM_MS = 1500;

// The person as one whole head: their portrait on a single sheet, the person (from the face
// step's mask) rounded into a volume, and the face's measured relief on top of it. Hair, ears
// and neck turn with the face, and there is no line where a face would meet a card behind it.
// Lit softly, so its depth shows as the head turns. The head drifts a little; the eyes glance
// and blink (faceEyes.ts). The twin has no voice, so the mouth stays still.
// Not a photorealistic head, and always labelled as an AI twin.
const GRID = 160; // squares a side
const ROUND = 0.42; // how far the middle of the head stands out from its outline
const ROUND_IN = 0.2; // how far in from the outline (a part of the width) it is fully round
const RELIEF = 0.75; // how much of the face's measured depth it keeps: all of it looked rubbery

const loadImage = (url: string | undefined) =>
  new Promise<HTMLImageElement | null>((done) => {
    if (!url) return done(null);
    const image = new Image();
    image.onload = () => done(image);
    image.onerror = () => done(null);
    image.src = url;
  });

// How surely each point of the portrait is the person, at `size` pixels a side, and with `fade`
// faded towards the corners, for its edges. Without a mask: an oval around the face and a neck.
function personCanvas(mask: HTMLImageElement | null, face: Float32Array, size: number, fade: boolean) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const paint = canvas.getContext("2d", { willReadFrequently: true })!;
  const toPixel = (v: number) => ((v + 1) / 2) * size;
  if (mask) {
    paint.drawImage(mask, 0, 0, size, size);
  } else {
    const xs = FACE_OVAL.map((i) => face[i * 3]);
    const ys = FACE_OVAL.map((i) => face[i * 3 + 1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    paint.fillStyle = "#000";
    paint.fillRect(0, 0, size, size);
    paint.filter = `blur(${size / 60}px)`;
    paint.fillStyle = "#fff";
    paint.beginPath();
    const [cx, cy] = [toPixel((x0 + x1) / 2), size - toPixel((y0 + y1) / 2 + 0.06)];
    paint.ellipse(cx, cy, ((x1 - x0) / 2) * 1.35 * (size / 2), ((y1 - y0) / 2) * 1.35 * (size / 2), 0, 0, Math.PI * 2);
    paint.fill();
    const neck = ((x1 - x0) / 2) * 0.62 * (size / 2);
    paint.fillRect(cx - neck, size - toPixel(y0) - size * 0.02, neck * 2, size);
    paint.filter = "none";
  }
  if (!fade) return canvas;
  // Solid over the head, fading only towards the corners.
  paint.globalCompositeOperation = "multiply";
  const half = size / 2;
  const gradient = paint.createRadialGradient(half, half * 0.97, half * 0.75, half, half, half * 1.03);
  gradient.addColorStop(0, "#fff");
  gradient.addColorStop(1, "#000");
  paint.fillStyle = gradient;
  paint.fillRect(0, 0, size, size);
  paint.globalCompositeOperation = "source-over";
  return canvas;
}

// The depth of every point of the sheet: rounded from the person's outline in, with the face's
// relief on top, smoothed so nothing tears where it changes. The face's outline sits near 0,
// where the face mesh used to be; the edges of the head lie further back.
function headDepth(person: Float32Array, face: Float32Array, side: number): Float32Array {
  // How far each point is inside the person, in squares (two passes of a chamfer). Past the
  // edge of the portrait the person goes on where they touch it (the neck, the shoulders).
  const inside = new Float32Array(side * side);
  for (let i = 0; i < inside.length; i++) inside[i] = person[i] > 0.5 ? 1e9 : 0;
  const at = (r: number, c: number) => {
    if (r >= 0 && c >= 0 && r < side && c < side) return inside[r * side + c];
    const [rr, cc] = [Math.min(side - 1, Math.max(0, r)), Math.min(side - 1, Math.max(0, c))];
    return person[rr * side + cc] > 0.5 ? 1e9 : 0;
  };
  const DIAGONAL = Math.SQRT2;
  for (let r = 0; r < side; r++) {
    for (let c = 0; c < side; c++) {
      const i = r * side + c;
      if (inside[i]) {
        inside[i] = Math.min(
          inside[i],
          at(r - 1, c) + 1,
          at(r, c - 1) + 1,
          at(r - 1, c - 1) + DIAGONAL,
          at(r - 1, c + 1) + DIAGONAL,
        );
      }
    }
  }
  for (let r = side - 1; r >= 0; r--) {
    for (let c = side - 1; c >= 0; c--) {
      const i = r * side + c;
      if (inside[i]) {
        inside[i] = Math.min(
          inside[i],
          at(r + 1, c) + 1,
          at(r, c + 1) + 1,
          at(r + 1, c + 1) + DIAGONAL,
          at(r + 1, c - 1) + DIAGONAL,
        );
      }
    }
  }

  const depthAt = faceDepth(face, FACE_TRIANGLES);
  const oval = FACE_OVAL.map((i) => [face[i * 3], face[i * 3 + 1]] as const);
  const rim = FACE_OVAL.reduce((sum, i) => sum + face[i * 3 + 2], 0) / FACE_OVAL.length;
  const within = (x: number, y: number) => {
    let found = false;
    for (let i = 0, j = oval.length - 1; i < oval.length; j = i++) {
      const [xi, yi] = oval[i];
      const [xj, yj] = oval[j];
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) found = !found;
    }
    return found;
  };

  const depth = new Float32Array(side * side);
  const fully = side * ROUND_IN;
  for (let r = 0; r < side; r++) {
    for (let c = 0; c < side; c++) {
      const i = r * side + c;
      const d = Math.min(1, inside[i] / fully);
      const round = Math.sqrt(Math.max(0, 1 - (1 - d) ** 2));
      const [x, y] = [(c / (side - 1)) * 2 - 1, 1 - (r / (side - 1)) * 2];
      const relief = within(x, y) ? Math.max(0, depthAt(x, y) - rim) * RELIEF : 0;
      depth[i] = ROUND * round + relief - ROUND;
    }
  }
  for (let pass = 0; pass < 3; pass++) {
    const copy = depth.slice();
    for (let r = 1; r < side - 1; r++) {
      for (let c = 1; c < side - 1; c++) {
        let sum = 0;
        for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) sum += copy[(r + dr) * side + c + dc];
        depth[r * side + c] = sum / 9;
      }
    }
  }
  return depth;
}

function createHead(
  points: [number, number, number][],
  texture: THREE.Texture,
  mask: HTMLImageElement | null,
  eyes: EyeUniforms,
  morphStart: { current: number | null },
) {
  const scene = new THREE.Scene();
  // Orthographic: straight ahead, the head is exactly the portrait. It still turns, so its
  // depth still shows.
  const camera = new THREE.OrthographicCamera(-1.045, 1.045, 1.045, -1.045, 0.1, 20);
  camera.position.set(0, 0, 4.2);

  // The face's points in the sheet's coordinates: x and y -1..1, z towards the camera.
  const face = new Float32Array(Math.min(points.length, 468) * 3);
  for (let i = 0; i < face.length / 3; i++) {
    const [x, y, z] = points[i];
    face.set([(x - 0.5) * 2, -(y - 0.5) * 2, -z * 2], i * 3);
  }

  const side = GRID + 1;
  const small = personCanvas(mask, face, side, false).getContext("2d")!.getImageData(0, 0, side, side).data;
  const person = new Float32Array(side * side);
  for (let i = 0; i < person.length; i++) person[i] = small[i * 4] / 255;
  const depth = headDepth(person, face, side);

  const geometry = new THREE.PlaneGeometry(2, 2, GRID, GRID);
  const positions = geometry.attributes.position.array as Float32Array;
  for (let i = 0; i < depth.length; i++) positions[i * 3 + 2] = depth[i];
  geometry.computeVertexNormals();
  const alpha = new THREE.CanvasTexture(personCanvas(mask, face, 512, true));
  const material = withEyes(
    new THREE.MeshLambertMaterial({
      map: texture,
      alphaMap: alpha,
      transparent: true,
      // A little behind its true depth, so Ditto in the same place is drawn over it.
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    }),
    eyes,
  );
  const sheet = new THREE.Mesh(geometry, material);
  sheet.visible = false;

  // Light in three.js's units: π is the whole photo's brightness on a surface facing it.
  scene.add(new THREE.AmbientLight(0xffffff, Math.PI * AMBIENT));
  const key = new THREE.DirectionalLight(0xffffff, Math.PI * KEY);
  key.position.set(0, 0, 1); // from the camera: straight ahead, the head is the photo
  scene.add(key);

  // The depth of the sheet at any point, for Ditto to land on.
  const sample = (x: number, y: number) => {
    const c = Math.min(GRID, Math.max(0, ((x + 1) / 2) * GRID));
    const r = Math.min(GRID, Math.max(0, ((1 - y) / 2) * GRID));
    const [c0, r0] = [Math.min(GRID - 1, Math.floor(c)), Math.min(GRID - 1, Math.floor(r))];
    const [fc, fr] = [c - c0, r - r0];
    const v = (rr: number, cc: number) => depth[rr * side + cc];
    const top = v(r0, c0) * (1 - fc) + v(r0, c0 + 1) * fc;
    const bottom = v(r0 + 1, c0) * (1 - fc) + v(r0 + 1, c0 + 1) * fc;
    return top * (1 - fr) + bottom * fr;
  };

  // The head turns around a point behind the face, as a real head does, and stays where the
  // portrait has it: the sheet fills the view, its edges faded.
  const xs = FACE_OVAL.map((i) => face[i * 3]);
  const ys = FACE_OVAL.map((i) => face[i * 3 + 1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const centre = new THREE.Vector3((x0 + x1) / 2, (y0 + y1) / 2, 0);
  centre.z = sample(centre.x, centre.y);
  const head = new THREE.Group();
  sheet.position.set(-centre.x, -centre.y, -centre.z - 0.3);
  head.position.set(centre.x, centre.y, 0);
  head.add(sheet);
  scene.add(head);

  // Ditto, in the sheet's own coordinates, so that at the end of its change it lies exactly on
  // the face, with the face's shape and image. Its back stays just behind the face.
  const [halfWidth, halfHeight] = [(x1 - x0) / 2, (y1 - y0) / 2];
  let backZ = Infinity;
  for (let k = 0; k < 48; k++) {
    const angle = (k / 48) * Math.PI * 2;
    backZ = Math.min(backZ, sample(centre.x + Math.cos(angle) * halfWidth, centre.y + Math.sin(angle) * halfHeight));
  }
  const ditto = createDitto({ centre, halfWidth, halfHeight, depthAt: sample, backZ: backZ - 0.03 }, texture);
  ditto.group.position.copy(sheet.position);
  head.add(ditto.group);

  let live = false;
  return {
    scene,
    camera,
    live: () => live,
    changing: () => morphStart.current !== null && performance.now() - morphStart.current < TRANSFORM_MS + 100,
    update(t: number, quiet: boolean) {
      // Before: Ditto wobbles. Then it becomes the face while the head comes up around it, and
      // the head takes over only once the change is complete.
      const begun = morphStart.current;
      const progress = begun === null ? 0 : Math.min(1, (performance.now() - begun) / TRANSFORM_MS);
      ditto.update(quiet ? 0 : t, smoothstep(0, 1, progress), begun === null && !quiet ? 1 : 0);
      live = progress >= 1;
      ditto.group.visible = !live;
      sheet.visible = progress > 0.45;
      material.opacity = smoothstep(0.45, 1, progress);
      if (quiet) return;

      // A slow drift that never quite repeats.
      head.rotation.y = sway(t, 0.055, 0.21, 0.347, 0);
      head.rotation.x = sway(t, 0.02, 0.27, 0.443, 1.1);
      head.rotation.z = sway(t, 0.008, 0.16, 0.29, 2.3);
      // A breath: barely there, but a face that never moves at all looks like a picture.
      head.position.y = centre.y + 0.004 * Math.sin(t * 1.3);
    },
    dispose() {
      geometry.dispose();
      material.dispose();
      alpha.dispose();
      ditto.dispose();
    },
  };
}

export function Face() {
  const [face, setFace] = useState<FaceInfo | null>(null);
  const [phase, setPhase] = useState<Phase>("ditto");
  const holder = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(savedFollow);
  const [choosing, setChoosing] = useState(false);
  // Read on every frame: switching it on or off does not rebuild the scene.
  const following = useRef(follow);
  following.current = follow;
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

  // Loaded again when another photo is chosen: the new face then grows out of Ditto.
  useEffect(() => {
    const load = () =>
      getJson<FaceInfo>("/api/face")
        .then(setFace)
        .catch(() => setFace({ available: false }));
    load();
    window.addEventListener(FACE_CHANGED, load);
    return () => window.removeEventListener(FACE_CHANGED, load);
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

    let gone = false;
    const eyes = eyeUniforms();
    const texture = new THREE.TextureLoader().load(face.portrait, (loaded) => {
      if (!gone) findEyes(loaded.image as HTMLImageElement, points, eyes);
    });
    texture.colorSpace = THREE.SRGBColorSpace;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const motion = eyeMotion();
    const pointer = followPointer(element);
    let stage: ReturnType<typeof createHead> | null = null;
    let stop = () => {};

    // The head's shape comes from the face step's mask: drawn once it is in (a moment).
    void loadImage(face.mask).then((mask) => {
      if (gone) return;
      const shown = createHead(points, texture, mask, eyes, morphStart);
      stage = shown;
      const start = performance.now();
      const draw = (now: number) => {
        const t = (now - start) / 1000;
        // The eyes live once the face is there. With reduced motion the head keeps still, but
        // the eyes still glance and blink: small, and what makes a face look alive.
        const look = following.current ? pointer.look() : null;
        const eye = shown.live() ? motion.update(t, look) : { x: 0, y: 0, blink: 0 };
        applyLook(eyes, eye.x, eye.y, eye.blink);
        shown.update(t, still);
        renderer.render(shown.scene, shown.camera);
      };
      draw(start);
      // Every frame while something moves fast (a change, a blink, a glance); about half as
      // often while it only drifts.
      const fast = () => shown.changing() || motion.busy((performance.now() - start) / 1000);
      stop = startLoop(element, draw, fast);
    });

    return () => {
      gone = true;
      stop();
      pointer.stop();
      stage?.dispose();
      eyes.eyeMap.value.dispose();
      texture.dispose();
      renderer.dispose();
      element.removeChild(renderer.domElement);
    };
  }, [face]);

  if (!face?.available) return null;
  return (
    <>
      <div className="face" onClick={() => phase === "face" && play()} title="Πάτα για να το ξαναδείς">
        <div className="face-canvas" ref={holder} />
        <span className="face-badge">AI twin</span>
        <button
          type="button"
          className="face-follow"
          aria-pressed={follow}
          title="Τα μάτια ακολουθούν τον κέρσορα"
          onClick={(event) => {
            event.stopPropagation();
            const next = !follow;
            setFollow(next);
            try {
              window.localStorage.setItem(FOLLOW_KEY, next ? "on" : "off");
            } catch {
              // Not kept: this browser stores nothing for the page.
            }
          }}
        >
          <span className="face-follow-switch" aria-hidden="true" />
          Κέρσορας
        </button>
        <button
          type="button"
          className="face-photo"
          title="Άλλη φωτογραφία για το πρόσωπο και το προφίλ"
          onClick={(event) => {
            event.stopPropagation();
            setChoosing(true);
          }}
        >
          Φωτογραφία
        </button>
      </div>
      {choosing && <PhotoChoice onClose={() => setChoosing(false)} />}
    </>
  );
}
