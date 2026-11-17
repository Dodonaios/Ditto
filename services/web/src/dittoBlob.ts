// Ditto in 3D, for the face scene: the Pokémon the project is named after, as a fan homage.
// Its shape is traced from the team's own 3D model (dittoShape.ts): the outline seen from the
// front, a thick body with a fairly flat front, thinner arms, a flat base, dot eyes and an open
// slit of a mouth.
//
// It does not fade into the face: it becomes it. Every point of its surface knows from the
// start where it will land on the face, and its colour knows which pixel of the portrait it
// will turn into. The shader slides the shape and the colour from one to the other, with a
// jelly ripple on the way. At the end it has the face's shape and image, and the live face
// (which blinks and speaks) takes its place without a visible change.
import * as THREE from "three";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { EYE_RADIUS, EYES, MOUTH, OUTLINE } from "./dittoShape";

export type FaceFrame = {
  centre: THREE.Vector3; // the middle of the face, in the face mesh's own coordinates
  halfWidth: number;
  halfHeight: number;
  depthAt: (x: number, y: number) => number; // the face surface's depth at a point of the face
  backZ: number; // just in front of the portrait card behind the face
};

export type DittoMorph = {
  group: THREE.Group;
  // morph: 0 is Ditto, 1 is the face. wobble: 0 still, 1 the waiting wobble.
  update: (time: number, morph: number, wobble: number) => void;
  dispose: () => void;
};

const SAMPLES = 720;
const DEPTH = 0.8; // front to back of the thickest part, in half-widths
const PLATEAU = 0.55; // how far in (as a share of the deepest point) the front stops rising
const FLOOR = -0.84; // the base it sits on, for the shadow
const GRID = 220;
const EXTENT = 1.15;

// The traced outline as a smooth closed curve (Catmull-Rom through the points).
function smoothOutline(): [number, number][] {
  const n = OUTLINE.length;
  const curve: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    const [p0, p1, p2, p3] = [-1, 0, 1, 2].map((k) => OUTLINE[(i + k + n) % n]);
    for (let step = 0; step < 6; step++) {
      const t = step / 6;
      const [t2, t3] = [t * t, t * t * t];
      const at = (c: 0 | 1) =>
        0.5 *
        (2 * p1[c] +
          (-p0[c] + p2[c]) * t +
          (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2 +
          (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3);
      curve.push([at(0), at(1)]);
    }
  }
  return curve;
}

const CURVE = smoothOutline();

// A point from which every part of the outline is in plain sight: going round the outline, the
// direction from it only ever turns one way. The raised arm leans out, so the middle of the body
// is not such a point; seen from it, a strip of the arm would come out paper thin.
function viewpoint(): [number, number] {
  let best: [number, number] = [0, 0];
  let bestDistance = Infinity;
  for (let gx = -0.6; gx <= 0.6001; gx += 0.04) {
    for (let gy = -0.5; gy <= 0.5001; gy += 0.04) {
      let sign = 0;
      let seen = true;
      for (let i = 0; i < CURVE.length && seen; i++) {
        const [ax, ay] = CURVE[i];
        const [bx, by] = CURVE[(i + 1) % CURVE.length];
        const turn = (ax - gx) * (by - gy) - (ay - gy) * (bx - gx);
        if (Math.abs(turn) < 1e-9) continue;
        if (sign === 0) sign = Math.sign(turn);
        else if (Math.sign(turn) !== sign) seen = false;
      }
      const distance = gx * gx + gy * gy;
      if (seen && distance < bestDistance) [best, bestDistance] = [[gx, gy], distance];
    }
  }
  return best;
}

const [CX, CY] = viewpoint();

// How far the outline reaches in every direction from that point: where the sphere's sides go.
function outlineRadius(): Float32Array {
  const radius = new Float32Array(SAMPLES);
  for (const [x, y] of CURVE) {
    const bin = Math.floor(((Math.atan2(y - CY, x - CX) + Math.PI) / (2 * Math.PI)) * SAMPLES) % SAMPLES;
    radius[bin] = Math.max(radius[bin], Math.hypot(x - CX, y - CY));
  }
  for (let i = 0; i < SAMPLES; i++) {
    if (radius[i] > 0) continue;
    let [before, after] = [1, 1];
    while (radius[(i - before + SAMPLES) % SAMPLES] === 0) before++;
    while (radius[(i + after) % SAMPLES] === 0) after++;
    const a = radius[(i - before + SAMPLES) % SAMPLES];
    const b = radius[(i + after) % SAMPLES];
    radius[i] = a + ((b - a) * before) / (before + after);
  }
  return radius;
}

const RADIUS = outlineRadius();

function radiusAt(angle: number): number {
  const t = ((angle + Math.PI) / (2 * Math.PI)) * SAMPLES;
  const i = Math.floor(t) % SAMPLES;
  const f = t - Math.floor(t);
  return RADIUS[i] * (1 - f) + RADIUS[(i + 1) % SAMPLES] * f;
}

// For every point of a grid over the front view: how far inside the outline it is (0 outside).
// The body's thickness follows this distance, so the edge is rounded everywhere, thin parts
// (the arms) come out thin, and corners of the outline soften as they go inwards.
function insideDistance(): { field: Float32Array; deepest: number } {
  const field = new Float32Array(GRID * GRID);
  let deepest = 0;
  for (let row = 0; row < GRID; row++) {
    const y = -EXTENT + ((row + 0.5) / GRID) * 2 * EXTENT;
    for (let col = 0; col < GRID; col++) {
      const x = -EXTENT + ((col + 0.5) / GRID) * 2 * EXTENT;
      let inside = false;
      let nearest = Infinity;
      for (let i = 0, j = CURVE.length - 1; i < CURVE.length; j = i++) {
        const [xi, yi] = CURVE[i];
        const [xj, yj] = CURVE[j];
        if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
        const [dx, dy] = [xj - xi, yj - yi];
        const t = Math.max(0, Math.min(1, ((x - xi) * dx + (y - yi) * dy) / (dx * dx + dy * dy)));
        nearest = Math.min(nearest, (x - xi - t * dx) ** 2 + (y - yi - t * dy) ** 2);
      }
      const distance = inside ? Math.sqrt(nearest) : 0;
      field[row * GRID + col] = distance;
      deepest = Math.max(deepest, distance);
    }
  }
  return { field, deepest };
}

// Worked out the first time Ditto is built (a fraction of a second), not when the page loads.
let distances: { field: Float32Array; deepest: number } | null = null;

function insideAt(x: number, y: number): number {
  distances ??= insideDistance();
  const INSIDE = distances.field;
  const fx = Math.max(0, Math.min(GRID - 1.001, ((x + EXTENT) / (2 * EXTENT)) * GRID - 0.5));
  const fy = Math.max(0, Math.min(GRID - 1.001, ((y + EXTENT) / (2 * EXTENT)) * GRID - 0.5));
  const [c, r] = [Math.floor(fx), Math.floor(fy)];
  const [u, v] = [fx - c, fy - r];
  const at = (cc: number, rr: number) => INSIDE[rr * GRID + cc];
  return (
    (at(c, r) * (1 - u) + at(c + 1, r) * u) * (1 - v) + (at(c, r + 1) * (1 - u) + at(c + 1, r + 1) * u) * v
  );
}

// A direction of the unit sphere to Ditto's body. Its sides go out to the outline; its front
// and back rise with the distance from the outline, round at the edge and fairly flat in the
// middle, as the model is. The back is a little shallower than the front.
function body(x: number, y: number, z: number): [number, number, number] {
  const side = Math.min(1, Math.hypot(x, y));
  const angle = Math.atan2(y, x);
  const out = radiusAt(angle) * Math.pow(side, 0.85) * 0.995;
  const [px, py] = [CX + Math.cos(angle) * out, CY + Math.sin(angle) * out];
  const inside = insideAt(px, py);
  const rise = Math.min(1, inside / (distances!.deepest * PLATEAU));
  const height = DEPTH * Math.sqrt(rise * (2 - rise));
  return [px, py, z >= 0 ? height : -0.85 * height];
}

const VERTEX = /* glsl */ `
  attribute vec3 rest;
  attribute vec3 target;
  attribute vec3 restNormal;
  attribute vec3 targetNormal;
  attribute vec3 dir;
  attribute vec2 front;
  uniform float uMorph;
  uniform float uTime;
  uniform float uWobble;
  uniform vec3 uCentre;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vDir;
  varying vec2 vFront;
  varying vec2 vUv;

  void main() {
    vFront = front;
    vec3 n = normalize(mix(restNormal, targetNormal, uMorph));
    vec3 offset = mix(rest, target, uMorph) - uCentre;
    // Waiting: squash and stretch, and the raised arm sways a little later than the body.
    float beat = sin(uTime * 6.0) * uWobble;
    offset.x *= 1.0 + 0.045 * beat;
    offset.y *= 1.0 - 0.055 * beat;
    float arm = smoothstep(0.35, 0.8, -dir.x) * smoothstep(0.2, 0.7, dir.y);
    offset.x += arm * 0.05 * sin(uTime * 6.0 - 0.9) * uWobble;
    // Changing: a jelly ripple, strongest half way and gone at both ends.
    float jelly = sin(3.14159 * uMorph);
    offset += n * 0.035 * jelly * sin(11.0 * dir.y + 7.0 * dir.x + uTime * 10.0);
    vec4 view = modelViewMatrix * vec4(uCentre + offset, 1.0);
    vNormal = normalize(normalMatrix * n);
    vView = -view.xyz;
    vDir = dir;
    vUv = uv;
    gl_Position = projectionMatrix * view;
  }
`;

const FRAGMENT = /* glsl */ `
  uniform sampler2D map;
  uniform vec3 uLight;
  uniform vec3 uBase;
  uniform vec3 uShade;
  uniform vec3 uInk;
  uniform vec3 uMouthDeep;
  uniform vec3 uMouthWarm;
  uniform vec2 uEyes[2];
  uniform float uEyeRadius;
  uniform vec2 uMouthLeft;
  uniform vec2 uMouthRight;
  uniform float uMouthTop[9];
  uniform float uMouthBottom[9];
  uniform float uMix;
  uniform float uFeatures;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vDir;
  varying vec2 vFront;
  varying vec2 vUv;

  // 1 inside a shape whose edge is at distance 0, with an edge one pixel soft.
  float inside(float distance) {
    float w = max(fwidth(distance), 1e-4);
    return 1.0 - smoothstep(-w, w, distance);
  }

  float edge(float values[9], float k) {
    int i = int(floor(k));
    return mix(values[i], values[min(i + 1, 8)], k - float(i));
  }

  void main() {
    vec3 n = normalize(vNormal);
    vec3 v = normalize(vView);
    vec3 l = normalize(vec3(-0.45, 0.7, 0.6));
    // Soft lilac, lit from the upper left; the light wraps a little, as on a soft body.
    float wrap = clamp((dot(n, l) + 0.3) / 1.3, 0.0, 1.0);
    vec3 colour = mix(uShade, mix(uBase, uLight, smoothstep(0.55, 1.0, wrap)), smoothstep(0.0, 0.75, wrap));
    colour *= mix(0.85, 1.0, smoothstep(-1.0, -0.3, vDir.y));
    colour += uLight * pow(1.0 - max(dot(n, v), 0.0), 3.0) * 0.18;
    colour += vec3(pow(max(dot(n, normalize(l + v)), 0.0), 18.0) * 0.06);

    if (vDir.z > 0.1) {
      // Dot eyes.
      float eyes = min(length(vFront - uEyes[0]), length(vFront - uEyes[1])) - uEyeRadius;
      // The mouth: an open slit between a top and a bottom edge measured on the model, closing
      // at both ends; red inside, deeper at the top, with a dark rim.
      vec2 across = uMouthRight - uMouthLeft;
      float span = length(across);
      vec2 along = across / span;
      vec2 local = vFront - uMouthLeft;
      float u = dot(local, along) / span;
      float h = dot(local, vec2(-along.y, along.x));
      float k = clamp((u - 0.05) / 0.9, 0.0, 1.0) * 8.0;
      float taper = smoothstep(0.0, 0.07, u) * (1.0 - smoothstep(0.93, 1.0, u));
      float top = edge(uMouthTop, k);
      float bottom = edge(uMouthBottom, k);
      float middle = 0.5 * (top + bottom);
      float opening = 0.62 * (top - bottom) * taper;
      // Beyond its ends the slit is closed; the distance keeps growing smoothly past them.
      float slit = max(abs(h - middle) - opening, max(-u, u - 1.0) * span);
      float rim = 0.009;
      float depth = clamp((h - bottom * taper) / max(top - bottom, 1e-3), 0.0, 1.0);
      vec3 mouth = mix(uMouthWarm, uMouthDeep, depth);
      vec3 features = colour;
      features = mix(features, uInk, inside(slit));
      features = mix(features, mouth, inside(slit + rim));
      features = mix(features, uInk, inside(eyes));
      colour = mix(colour, features, uFeatures);
    }
    gl_FragColor = vec4(mix(colour, texture2D(map, vUv).rgb, uMix), 1.0);
    #include <colorspace_fragment>
  }
`;

// A soft shadow under Ditto, on the backdrop: a dark oval that fades out at its edges.
function contactShadow(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const paint = canvas.getContext("2d")!;
  const shade = paint.createRadialGradient(64, 64, 0, 64, 64, 64);
  shade.addColorStop(0, "rgba(12,8,20,0.75)");
  shade.addColorStop(1, "rgba(12,8,20,0)");
  paint.fillStyle = shade;
  paint.fillRect(0, 0, 128, 128);
  const texture = new THREE.CanvasTexture(canvas);
  const material = new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false });
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(width, height), material);
  return { plane, material, texture };
}

// detail: 1 for the big Ditto that becomes the face; less for a small one, which needs fewer points.
export function createDitto(frame: FaceFrame, portrait: THREE.Texture, detail = 1): DittoMorph {
  // A finely divided sphere with no seam, so the outline is smooth and the normals have no crease.
  let geometry: THREE.BufferGeometry = new THREE.SphereGeometry(1, Math.round(180 * detail), Math.round(120 * detail));
  geometry.deleteAttribute("uv");
  geometry.deleteAttribute("normal");
  geometry = mergeVertices(geometry);
  const sphere = geometry.attributes.position as THREE.BufferAttribute;
  const count = sphere.count;

  const scale = frame.halfWidth * 1.14;
  const lift = 0.04;
  const rest = new Float32Array(count * 3);
  const target = new Float32Array(count * 3);
  const dir = new Float32Array(count * 3);
  const uv = new Float32Array(count * 2);
  const front = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    const [x, y, z] = [sphere.getX(i), sphere.getY(i), sphere.getZ(i)];
    dir.set([x, y, z], i * 3);
    // Ditto: in front of the face, about its width.
    const [bx, by, bz] = body(x, y, z);
    front.set([bx, by], i * 2);
    rest.set([frame.centre.x + bx * scale, frame.centre.y + by * scale + lift, bz * scale + 0.25], i * 3);
    // The face: the front of the sphere spreads over the face's outline and takes its depth;
    // the back lies flat just in front of the portrait card.
    const fx = frame.centre.x + x * frame.halfWidth;
    const fy = frame.centre.y + y * frame.halfHeight;
    const fz = z >= 0 ? frame.depthAt(fx, fy) : frame.backZ;
    target.set([fx, fy, fz], i * 3);
    // Mesh coordinates are image coordinates scaled to -1..1, so the texture follows directly.
    uv.set([fx / 2 + 0.5, fy / 2 + 0.5], i * 2);
  }

  const normalsOf = (positions: Float32Array) => {
    geometry.setAttribute("position", new THREE.BufferAttribute(positions.slice(), 3));
    geometry.computeVertexNormals();
    return (geometry.attributes.normal as THREE.BufferAttribute).array.slice() as Float32Array;
  };
  const restNormal = normalsOf(rest);
  const targetNormal = normalsOf(target);
  geometry.setAttribute("position", new THREE.BufferAttribute(rest.slice(), 3));
  geometry.setAttribute("rest", new THREE.BufferAttribute(rest, 3));
  geometry.setAttribute("target", new THREE.BufferAttribute(target, 3));
  geometry.setAttribute("restNormal", new THREE.BufferAttribute(restNormal, 3));
  geometry.setAttribute("targetNormal", new THREE.BufferAttribute(targetNormal, 3));
  geometry.setAttribute("dir", new THREE.BufferAttribute(dir, 3));
  geometry.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  geometry.setAttribute("front", new THREE.BufferAttribute(front, 2));

  const uniforms = {
    map: { value: portrait },
    // The model's soft lilac, and its red mouth.
    uLight: { value: new THREE.Color("#e2d6f3") },
    uBase: { value: new THREE.Color("#c8b3e6") },
    uShade: { value: new THREE.Color("#9a82c4") },
    uInk: { value: new THREE.Color("#1d1424") },
    uMouthDeep: { value: new THREE.Color("#9e2632") },
    uMouthWarm: { value: new THREE.Color("#ec6b63") },
    uEyes: { value: EYES.map(([x, y]) => new THREE.Vector2(x, y)) },
    uEyeRadius: { value: EYE_RADIUS },
    uMouthLeft: { value: new THREE.Vector2(...MOUTH.left) },
    uMouthRight: { value: new THREE.Vector2(...MOUTH.right) },
    uMouthTop: { value: [...MOUTH.top] },
    uMouthBottom: { value: [...MOUTH.bottom] },
    uCentre: { value: frame.centre.clone() },
    uMorph: { value: 0 },
    uMix: { value: 0 },
    uFeatures: { value: 1 },
    uTime: { value: 0 },
    uWobble: { value: 1 },
  };
  const material = new THREE.ShaderMaterial({ vertexShader: VERTEX, fragmentShader: FRAGMENT, uniforms });
  const mesh = new THREE.Mesh(geometry, material);
  // The shape moves in the shader, so the bounds three.js would compute are stale: always draw.
  mesh.frustumCulled = false;

  const shadow = contactShadow(scale * 3.0, scale * 0.6);
  shadow.plane.position.set(frame.centre.x, frame.centre.y + FLOOR * scale + lift, 0.25 - DEPTH * scale);
  shadow.plane.renderOrder = -1;

  const group = new THREE.Group();
  group.add(shadow.plane, mesh);

  return {
    group,
    update(time, morph, wobble) {
      uniforms.uTime.value = time;
      uniforms.uMorph.value = morph;
      uniforms.uWobble.value = wobble;
      // The eyes and mouth go first; the portrait's colours arrive as the shape settles.
      uniforms.uFeatures.value = 1 - THREE.MathUtils.smoothstep(morph, 0, 0.3);
      uniforms.uMix.value = THREE.MathUtils.smoothstep(morph, 0.3, 0.92);
      shadow.material.opacity = 1 - THREE.MathUtils.smoothstep(morph, 0, 0.4);
      group.visible = morph < 1;
    },
    dispose() {
      geometry.dispose();
      material.dispose();
      shadow.plane.geometry.dispose();
      shadow.material.dispose();
      shadow.texture.dispose();
    },
  };
}

// The depth of the face surface at a point of the face, from its triangles; outside them,
// the depth of the nearest of its points. Triangles are sorted into a grid first, so each
// lookup checks only the few that can contain the point.
export function faceDepth(points: Float32Array, triangles: readonly number[]) {
  const cells = 32;
  let [minX, minY, maxX, maxY] = [Infinity, Infinity, -Infinity, -Infinity];
  for (let i = 0; i < points.length; i += 3) {
    minX = Math.min(minX, points[i]);
    maxX = Math.max(maxX, points[i]);
    minY = Math.min(minY, points[i + 1]);
    maxY = Math.max(maxY, points[i + 1]);
  }
  const cellOf = (value: number, low: number, high: number) =>
    Math.min(cells - 1, Math.max(0, Math.floor(((value - low) / (high - low)) * cells)));
  const grid: number[][] = Array.from({ length: cells * cells }, () => []);
  for (let t = 0; t < triangles.length; t += 3) {
    const xs = [0, 1, 2].map((k) => points[triangles[t + k] * 3]);
    const ys = [0, 1, 2].map((k) => points[triangles[t + k] * 3 + 1]);
    for (let cx = cellOf(Math.min(...xs), minX, maxX); cx <= cellOf(Math.max(...xs), minX, maxX); cx++) {
      for (let cy = cellOf(Math.min(...ys), minY, maxY); cy <= cellOf(Math.max(...ys), minY, maxY); cy++) {
        grid[cy * cells + cx].push(t);
      }
    }
  }

  return (x: number, y: number): number => {
    if (x >= minX && x <= maxX && y >= minY && y <= maxY) {
      for (const t of grid[cellOf(y, minY, maxY) * cells + cellOf(x, minX, maxX)]) {
        const [a, b, c] = [triangles[t] * 3, triangles[t + 1] * 3, triangles[t + 2] * 3];
        const [ax, ay, bx, by, cx, cy] = [points[a], points[a + 1], points[b], points[b + 1], points[c], points[c + 1]];
        const area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
        if (Math.abs(area) < 1e-12) continue;
        const u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / area;
        const v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / area;
        if (u >= 0 && v >= 0 && u + v <= 1) {
          return u * points[a + 2] + v * points[b + 2] + (1 - u - v) * points[c + 2];
        }
      }
    }
    let best = Infinity;
    let depth = 0;
    for (let i = 0; i < points.length; i += 3) {
      const d = (points[i] - x) ** 2 + (points[i + 1] - y) ** 2;
      if (d < best) [best, depth] = [d, points[i + 2]];
    }
    return depth;
  };
}
