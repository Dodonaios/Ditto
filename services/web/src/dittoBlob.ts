// Ditto in 3D, for the face scene: the Pokémon the project is named after, as a fan homage
// modelled here by hand (see Ditto.tsx). A soft, jelly-like body: a tall dome with the left arm
// raised, a wavy top, a round hand on the right and a base that spreads; dot eyes and a long
// thin mouth.
//
// It does not fade into the face: it becomes it. Every point of its surface knows from the
// start where it will land on the face, and its colour knows which pixel of the portrait it
// will turn into. The shader slides the shape and the colour from one to the other, with a
// jelly ripple on the way. At the end it has the face's shape and image, and the live face
// (which blinks and speaks) takes its place without a visible change.
import * as THREE from "three";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";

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

const gauss = (x: number, centre: number, width: number) => Math.exp(-(((x - centre) / width) ** 2));
// A bump with a broad, rounded top, for the arms: a plain bell curve would end in a point.
const lobe = (x: number, centre: number, width: number) => Math.exp(-(((x - centre) / width) ** 4));
const smooth = (t: number) => {
  const c = Math.min(1, Math.max(0, t));
  return c * c * (3 - 2 * c);
};

// The outline seen from the front, as how far each direction reaches beyond a circle:
// positive bumps push out, negative ones pull in.
function outlineBumps(angle: number): number {
  return (
    0.46 * lobe(angle, 2.3, 0.25) + // the left arm, raised
    -0.1 * gauss(angle, 1.92, 0.12) + // the dip between the arm and the head
    0.14 * gauss(angle, 1.48, 0.26) + // the top
    -0.04 * gauss(angle, 1.18, 0.1) + // a small dip
    0.12 * gauss(angle, 0.96, 0.2) + // the top, right
    -0.05 * gauss(angle, 0.58, 0.14) + // the shoulder
    0.2 * lobe(angle, 0.12, 0.22) + // the right hand
    -0.06 * gauss(angle, 2.95, 0.22) // the waist under the arm
  );
}

// A direction of the unit sphere to Ditto's body, about 2 wide. The bumps act on the outline and
// vanish towards the front and the back, so the front stays a smooth face for the eyes.
function body(x: number, y: number, z: number): [number, number, number] {
  const outline = Math.sqrt(x * x + y * y);
  const bumps = outlineBumps(Math.atan2(y, x));
  const reach = 1 + outline ** 3 * bumps;
  const raw = y * 1.02 * reach;
  // The base spreads and sits flat, both along smooth curves so no crease shows.
  const spread = 1 + 0.3 * smooth((-0.05 - raw) / 0.85);
  const soft = 0.13;
  const py = -0.8 + soft * Math.log(1 + Math.exp((raw + 0.8) / soft));
  // Arms are thinner than the body.
  const depth = 0.74 / (1 + 0.45 * Math.max(0, bumps) * outline ** 3);
  return [x * reach * spread, py, z * depth * spread];
}

const VERTEX = /* glsl */ `
  attribute vec3 rest;
  attribute vec3 target;
  attribute vec3 restNormal;
  attribute vec3 targetNormal;
  attribute vec3 dir;
  uniform float uMorph;
  uniform float uTime;
  uniform float uWobble;
  uniform vec3 uCentre;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vDir;
  varying vec2 vUv;

  void main() {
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
  uniform vec3 uTop;
  uniform vec3 uBottom;
  uniform vec3 uDeep;
  uniform vec3 uInk;
  uniform float uMix;
  uniform float uFeatures;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vDir;
  varying vec2 vUv;

  float segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a;
    vec2 ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
  }

  // 1 inside a shape whose edge is at distance 0, with an edge one pixel soft.
  float ink(float distance) {
    float w = fwidth(distance);
    return 1.0 - smoothstep(-w, w, distance);
  }

  void main() {
    vec3 n = normalize(vNormal);
    vec3 v = normalize(vView);
    vec3 l = normalize(vec3(-0.5, 0.75, 0.55));
    // Jelly: light wraps around the body, so the shadow side stays soft and coloured.
    float wrap = clamp((dot(n, l) + 0.45) / 1.45, 0.0, 1.0);
    vec3 body = mix(uBottom, uTop, smoothstep(-0.7, 0.85, n.y));
    vec3 colour = mix(uDeep, body, 0.35 + 0.65 * wrap);
    // Darker where it rests on the ground.
    colour *= mix(0.8, 1.0, smoothstep(-1.0, -0.2, vDir.y));
    // A bright rim, as light passes through the thin edges, and a soft glossy spot.
    float rim = pow(1.0 - max(dot(n, v), 0.0), 2.4);
    colour += uTop * rim * 0.5;
    float gloss = pow(max(dot(n, normalize(l + v)), 0.0), 36.0);
    colour += vec3(1.0) * gloss * 0.35;
    // Upright oval eyes far apart and a long thin mouth with a slight curve, on the front.
    if (vDir.z > 0.15) {
      vec2 q = vDir.xy;
      float left = length((q - vec2(-0.2, 0.36)) * vec2(1.0, 0.72)) - 0.026;
      float right = length((q - vec2(0.23, 0.34)) * vec2(1.0, 0.72)) - 0.026;
      float sag = 0.025 * (1.0 - pow((q.x - 0.015) / 0.39, 2.0));
      float mouth = segment(q + vec2(0.0, sag), vec2(-0.37, 0.15), vec2(0.4, 0.13)) - 0.0075;
      float mark = max(ink(min(left, right)), ink(mouth));
      colour = mix(colour, uInk, mark * uFeatures);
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

export function createDitto(frame: FaceFrame, portrait: THREE.Texture): DittoMorph {
  // A finely divided sphere with no seam, so the outline is smooth and the normals have no crease.
  let geometry: THREE.BufferGeometry = new THREE.SphereGeometry(1, 160, 110);
  geometry.deleteAttribute("uv");
  geometry.deleteAttribute("normal");
  geometry = mergeVertices(geometry);
  const sphere = geometry.attributes.position as THREE.BufferAttribute;
  const count = sphere.count;

  const scale = frame.halfWidth * 1.02;
  const lift = 0.04;
  const rest = new Float32Array(count * 3);
  const target = new Float32Array(count * 3);
  const dir = new Float32Array(count * 3);
  const uv = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    const [x, y, z] = [sphere.getX(i), sphere.getY(i), sphere.getZ(i)];
    dir.set([x, y, z], i * 3);
    // Ditto: in front of the face, about its width.
    const [bx, by, bz] = body(x, y, z);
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

  const uniforms = {
    map: { value: portrait },
    uTop: { value: new THREE.Color("#ecd6f7") },
    uBottom: { value: new THREE.Color("#a873c9") },
    uDeep: { value: new THREE.Color("#5e3383") },
    uInk: { value: new THREE.Color("#140c18") },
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
  shadow.plane.position.set(frame.centre.x, frame.centre.y - 0.8 * scale + lift, 0.25 - 0.85 * scale);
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
