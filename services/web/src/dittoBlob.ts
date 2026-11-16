// Ditto in 3D, for the face scene: the Pokémon the project is named after, as a fan homage
// modelled here by hand (see Ditto.tsx). A soft, jelly-like blob with one arm raised, dot eyes
// and a long thin mouth.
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
  mesh: THREE.Mesh;
  // morph: 0 is Ditto, 1 is the face. wobble: 0 still, 1 the waiting wobble.
  update: (time: number, morph: number, wobble: number) => void;
  dispose: () => void;
};

const gauss = (x: number, centre: number, width: number) => Math.exp(-(((x - centre) / width) ** 2));

// A direction of the unit sphere to Ditto's body, about 2 wide: a wavy top, the left arm up,
// a bump on the right, and a wide base that sits flat. Seen from the front, so the bumps are
// strongest at the outline and vanish towards the front and the back.
function body(x: number, y: number, z: number): [number, number, number] {
  const angle = Math.atan2(y, x); // around the outline seen from the front
  const outline = Math.sqrt(x * x + y * y);
  const bumps =
    0.5 * gauss(angle, 2.25, 0.22) + // the raised left arm
    0.22 * gauss(angle, 1.58, 0.28) + // top, middle
    0.2 * gauss(angle, 1.0, 0.26) + // top, right
    0.24 * gauss(angle, 0.18, 0.24) + // the right arm
    0.06 * gauss(angle, 2.95, 0.3); // the left side
  const reach = 1 + outline * outline * bumps;
  const raw = y * 1.0 * reach;
  // The base spreads and sits flat. Both are smooth curves: a sudden change of slope would
  // show as a crease across the body.
  const low = Math.min(1, Math.max(0, (-0.3 - raw) / 0.55));
  const spread = 1 + 0.35 * low * low * (3 - 2 * low);
  const soft = 0.06;
  const py = -0.78 + soft * Math.log(1 + Math.exp((raw + 0.78) / soft));
  return [x * reach * spread, py, z * 0.72 * (1 + 0.3 * outline * bumps) * spread];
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
    // Waiting: squash and stretch.
    float beat = sin(uTime * 6.5) * uWobble;
    offset.x *= 1.0 + 0.05 * beat;
    offset.y *= 1.0 - 0.06 * beat;
    // Changing: a jelly ripple that is strongest half way and gone at both ends.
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

  void main() {
    vec3 n = normalize(vNormal);
    vec3 v = normalize(vView);
    // Soft jelly: lighter on top, deeper below, lit from the upper left, a bright rim.
    vec3 body = mix(uBottom, uTop, smoothstep(-0.6, 0.9, n.y));
    float light = max(dot(n, normalize(vec3(-0.45, 0.65, 0.6))), 0.0);
    float rim = pow(1.0 - max(dot(n, v), 0.0), 2.2);
    vec3 ditto = body * (0.62 + 0.48 * light) + uTop * rim * 0.45;
    // Dot eyes far apart and a long thin mouth, on the front.
    if (vDir.z > 0.2) {
      vec2 q = vDir.xy;
      float eye = min(length(q - vec2(-0.21, 0.36)), length(q - vec2(0.24, 0.33)));
      float mouth = segment(q, vec2(-0.37, 0.14), vec2(0.4, 0.1));
      float ink = max(1.0 - smoothstep(0.028, 0.038, eye), 1.0 - smoothstep(0.008, 0.016, mouth));
      ditto = mix(ditto, uInk, ink * uFeatures);
    }
    gl_FragColor = vec4(mix(ditto, texture2D(map, vUv).rgb, uMix), 1.0);
    #include <colorspace_fragment>
  }
`;

export function createDitto(frame: FaceFrame, portrait: THREE.Texture): DittoMorph {
  // A smooth sphere with no seam, so the normals have no crease.
  let geometry: THREE.BufferGeometry = new THREE.SphereGeometry(1, 96, 64);
  geometry.deleteAttribute("uv");
  geometry.deleteAttribute("normal");
  geometry = mergeVertices(geometry);
  const sphere = geometry.attributes.position as THREE.BufferAttribute;
  const count = sphere.count;

  const scale = frame.halfWidth * 1.05;
  const rest = new Float32Array(count * 3);
  const target = new Float32Array(count * 3);
  const dir = new Float32Array(count * 3);
  const uv = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    const [x, y, z] = [sphere.getX(i), sphere.getY(i), sphere.getZ(i)];
    dir.set([x, y, z], i * 3);
    // Ditto: in front of the face, a little wider than it.
    const [bx, by, bz] = body(x, y, z);
    rest.set([frame.centre.x + bx * scale, frame.centre.y + by * scale + 0.05, bz * scale + 0.25], i * 3);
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
    uTop: { value: new THREE.Color("#e8cdf4") },
    uBottom: { value: new THREE.Color("#8f5bb3") },
    uInk: { value: new THREE.Color("#1c1222") },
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

  return {
    mesh,
    update(time, morph, wobble) {
      uniforms.uTime.value = time;
      uniforms.uMorph.value = morph;
      uniforms.uWobble.value = wobble;
      // The eyes and mouth go first; the portrait's colours arrive as the shape settles.
      uniforms.uFeatures.value = 1 - THREE.MathUtils.smoothstep(morph, 0, 0.3);
      uniforms.uMix.value = THREE.MathUtils.smoothstep(morph, 0.3, 0.92);
      mesh.visible = morph < 1;
    },
    dispose() {
      geometry.dispose();
      material.dispose();
    },
  };
}

// The depth of the face surface at a point of the face, from its triangles; outside them,
// the depth of the nearest of its points.
export function faceDepth(points: Float32Array, triangles: readonly number[]) {
  return (x: number, y: number): number => {
    for (let t = 0; t < triangles.length; t += 3) {
      const [a, b, c] = [triangles[t] * 3, triangles[t + 1] * 3, triangles[t + 2] * 3];
      const [ax, ay, bx, by, cx, cy] = [points[a], points[a + 1], points[b], points[b + 1], points[c], points[c + 1]];
      if (x < Math.min(ax, bx, cx) || x > Math.max(ax, bx, cx)) continue;
      if (y < Math.min(ay, by, cy) || y > Math.max(ay, by, cy)) continue;
      const area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      if (Math.abs(area) < 1e-12) continue;
      const u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / area;
      const v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / area;
      if (u >= 0 && v >= 0 && u + v <= 1) {
        return u * points[a + 2] + v * points[b + 2] + (1 - u - v) * points[c + 2];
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
