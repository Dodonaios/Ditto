import * as THREE from "three";

import { faceDepth } from "./dittoBlob";
import { type EyeUniforms, type Look, withEyes } from "./faceEyes";
import { FACE_TRIANGLES } from "./faceMesh";
import { CHIN, FACE_OVAL } from "./faceParts";

// The portrait as a living photo, the other view of the face beside the 3D mask: the photo
// itself, laid on a sheet with a little depth, like the "spatial" photos of phones. The person
// stands a little in front of the wall behind them and their face has its own soft relief, so
// as the view drifts and follows the cursor the wall moves behind them. One continuous sheet:
// no edge where a face meets a card. The eyes live (faceEyes.ts), the shoulders breathe, and a
// faint light moves across.

const GRID = 128; // squares a side
const PERSON = 0.3; // how far in front of the wall the person stands
const RELIEF = 0.75; // how much of the face's own depth shows
const SMOOTH = 4; // passes of blur over the depth, so nothing tears where it changes
const VIEW = 0.94; // how much of the photo shows: a little margin for the drift
const AMBIENT = 0.93;
const KEY = 0.07;

const sway = (t: number, amount: number, f1: number, f2: number, phase: number) =>
  amount * (0.62 * Math.sin(t * f1 + phase) + 0.38 * Math.sin(t * f2 + phase * 1.7));

function blur(values: Float32Array, side: number) {
  const copy = new Float32Array(values.length);
  for (let pass = 0; pass < SMOOTH; pass++) {
    for (const across of [true, false]) {
      copy.set(values);
      for (let row = 0; row < side; row++) {
        for (let col = 0; col < side; col++) {
          let [sum, count] = [0, 0];
          for (let k = -1; k <= 1; k++) {
            const [r, c] = across ? [row, col + k] : [row + k, col];
            if (r < 0 || c < 0 || r >= side || c >= side) continue;
            sum += copy[r * side + c];
            count++;
          }
          values[row * side + col] = sum / count;
        }
      }
    }
  }
}

function inside(x: number, y: number, polygon: [number, number][]) {
  let found = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i];
    const [xj, yj] = polygon[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) found = !found;
  }
  return found;
}

export function createLivePhoto(
  points: [number, number, number][],
  texture: THREE.Texture,
  maskUrl: string | undefined,
  eyes: EyeUniforms,
) {
  const side = GRID + 1;
  const geometry = new THREE.PlaneGeometry(2, 2, GRID, GRID);
  const positions = geometry.attributes.position.array as Float32Array;

  // The face's own depth, in the same units as the sheet: x and y -1..1, z towards the viewer.
  const face = new Float32Array(Math.min(points.length, 468) * 3);
  for (let i = 0; i < face.length / 3; i++) {
    const [x, y, z] = points[i];
    face.set([(x - 0.5) * 2, -(y - 0.5) * 2, -z * 2], i * 3);
  }
  const depthAt = faceDepth(face, FACE_TRIANGLES);
  const oval = FACE_OVAL.map((i) => [face[i * 3], face[i * 3 + 1]] as [number, number]);
  const rim = FACE_OVAL.reduce((sum, i) => sum + face[i * 3 + 2], 0) / FACE_OVAL.length;
  const relief = new Float32Array(side * side);
  for (let i = 0; i < side * side; i++) {
    const [x, y] = [positions[i * 3], positions[i * 3 + 1]];
    relief[i] = inside(x, y, oval) ? Math.max(0, depthAt(x, y) - rim) * RELIEF : 0;
  }
  const chin = face[CHIN * 3 + 1];

  // How surely each point is the person (1 everywhere until the mask is in, or without one).
  const person = new Float32Array(side * side).fill(1);
  const breath = new Float32Array(side * side);
  const shape = () => {
    const depth = new Float32Array(side * side);
    for (let i = 0; i < depth.length; i++) depth[i] = PERSON * person[i] + relief[i];
    blur(depth, side);
    const soft = person.slice();
    blur(soft, side);
    for (let i = 0; i < depth.length; i++) {
      positions[i * 3 + 2] = depth[i];
      // The shoulders rise most with a breath, the head a little.
      const below = Math.min(1, Math.max(0, (chin - positions[i * 3 + 1]) / 0.4));
      breath[i] = soft[i] * (0.3 + 0.7 * below);
    }
    geometry.attributes.position.needsUpdate = true;
    geometry.computeVertexNormals();
  };
  shape();
  const rest = positions.slice();

  let gone = false;
  if (maskUrl) {
    const image = new Image();
    image.onload = () => {
      if (gone) return;
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = side;
      const paint = canvas.getContext("2d", { willReadFrequently: true });
      if (!paint) return;
      paint.drawImage(image, 0, 0, side, side);
      const pixels = paint.getImageData(0, 0, side, side).data;
      for (let i = 0; i < side * side; i++) person[i] = pixels[i * 4] / 255;
      positions.set(rest);
      shape();
      rest.set(positions);
    };
    image.src = maskUrl;
  }

  const material = withEyes(new THREE.MeshLambertMaterial({ map: texture }), eyes);
  const sheet = new THREE.Mesh(geometry, material);
  // The view turns about the person, so they stay where they are and the wall moves behind.
  sheet.position.z = -PERSON;
  const view = new THREE.Group();
  view.add(sheet);

  const scene = new THREE.Scene();
  scene.add(view);
  scene.add(new THREE.AmbientLight(0xffffff, Math.PI * AMBIENT));
  const key = new THREE.DirectionalLight(0xffffff, Math.PI * KEY);
  scene.add(key);
  const camera = new THREE.OrthographicCamera(-VIEW, VIEW, VIEW, -VIEW, 0.1, 20);
  camera.position.set(0, 0, 4);

  const follow = { x: 0, y: 0 };
  return {
    scene,
    camera,
    live: () => true,
    changing: () => false,
    update(t: number, dt: number, look: Look, still: boolean) {
      if (still) return;
      const k = 1 - Math.exp(-dt * 2.2);
      follow.x += ((look.active ? look.x : 0) - follow.x) * k;
      follow.y += ((look.active ? look.y : 0) - follow.y) * k;
      view.rotation.y = sway(t, 0.03, 0.19, 0.31, 0.4) + follow.x * 0.075;
      view.rotation.x = sway(t, 0.014, 0.23, 0.41, 1.9) - follow.y * 0.045;

      const rise = 0.005 * Math.sin(t * 1.3);
      for (let i = 0; i < breath.length; i++) positions[i * 3 + 1] = rest[i * 3 + 1] + rise * breath[i];
      geometry.attributes.position.needsUpdate = true;

      key.position.set(0.55 * Math.sin(t * 0.13), 0.3 + 0.3 * Math.cos(t * 0.11), 1);
    },
    dispose() {
      gone = true;
      geometry.dispose();
      material.dispose();
    },
  };
}
