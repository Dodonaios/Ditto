import * as THREE from "three";

import { EYE_RINGS, IRISES } from "./faceParts";

// Living eyes on the portrait: they glance about a little and blink, without stretching the
// photo. Everything happens in the face's fragment shader, from a small map of
// where the eyes are in the image:
// - a glance moves the iris inside the eye opening; where it was, the white of the eye shows;
// - a blink slides the upper eyelid down over the eye, as skin, not as a stretched picture.

// How tall an eye opening may be, as a part of the image's height: the map stores it in 8 bits.
const HEIGHT_SCALE = 0.12;
const MAP_SIZE = 1024; // at most, in pixels

export type EyeUniforms = {
  eyeMap: { value: THREE.Texture };
  irisCentre: { value: THREE.Vector2[] };
  irisRadius: { value: number[] };
  scleraColour: { value: THREE.Vector3[] };
  eyeAspect: { value: number };
  gaze: { value: THREE.Vector2 };
  blink: { value: number };
};

export function eyeUniforms(): EyeUniforms {
  const none = new THREE.DataTexture(new Uint8Array(4), 1, 1);
  none.needsUpdate = true;
  return {
    eyeMap: { value: none },
    irisCentre: { value: [new THREE.Vector2(-9, -9), new THREE.Vector2(-9, -9)] },
    irisRadius: { value: [0, 0] },
    scleraColour: { value: [new THREE.Vector3(), new THREE.Vector3()] },
    eyeAspect: { value: 1 },
    gaze: { value: new THREE.Vector2() },
    blink: { value: 0 },
  };
}

const DECLARATIONS = /* glsl */ `
uniform sampler2D eyeMap;
uniform vec2 irisCentre[2];
uniform float irisRadius[2];
uniform vec3 scleraColour[2];
uniform float eyeAspect;
uniform vec2 gaze;
uniform float blink;
`;

// In the eye map: r = inside an eye opening; a = the opening and the upper lid's edge with its
// lashes above it, what a blink covers; g = how far down that (0 at its top, 1 at the lower
// lid); b = its height there.
const MAP_FRAGMENT = /* glsl */ `
#ifdef USE_MAP
  vec4 sampledDiffuseColor = texture2D( map, vMapUv );
  vec4 eyeInfo = texture2D( eyeMap, vMapUv );
  if ( eyeInfo.a > 0.004 ) {
    bool first = distance( vMapUv, irisCentre[0] ) < distance( vMapUv, irisCentre[1] );
    vec2 centre = first ? irisCentre[0] : irisCentre[1];
    float radius = first ? irisRadius[0] : irisRadius[1];
    vec3 sclera = first ? scleraColour[0] : scleraColour[1];
    vec2 aspect = vec2( eyeAspect, 1.0 );
    vec4 eye = sampledDiffuseColor;
    if ( radius > 0.0 && eyeInfo.r > 0.004 ) {
      // Where the iris was: the white of the eye beside it, mirrored across, or its colour.
      float wasIris = 1.0 - smoothstep( radius * 0.98, radius * 1.15, length( ( vMapUv - centre ) * aspect ) );
      float side = vMapUv.x - centre.x;
      vec2 mirror = vec2( centre.x + sign( side ) * ( 2.3 * radius / eyeAspect - abs( side ) ), vMapUv.y );
      vec3 white = mix( sclera, texture2D( map, mirror ).rgb, step( 0.5, texture2D( eyeMap, mirror ).r ) );
      eye.rgb = mix( eye.rgb, white, wasIris );
      // Where it is now. Its soft edge lies outside the cleared one: looking ahead, the eye is the photo.
      vec2 from = vMapUv - gaze;
      float isIris = 1.0 - smoothstep( radius * 1.15, radius * 1.3, length( ( from - centre ) * aspect ) );
      eye = mix( eye, texture2D( map, from ), isIris );
      eye = mix( sampledDiffuseColor, eye, eyeInfo.r );
    }
    // The upper eyelid comes down, its lashes first: the lid and the skin above it, moved down.
    float shut = blink * 1.1;
    float covered = clamp( ( shut - eyeInfo.g ) / 0.06, 0.0, 1.0 );
    vec4 lid = texture2D( map, vMapUv + vec2( 0.0, blink * eyeInfo.b * ${HEIGHT_SCALE.toFixed(3)} ) );
    eye = mix( eye, lid, covered );
    // The lid's edge, darker with its lashes and its shadow, wherever it is.
    float edge = 1.0 - smoothstep( 0.0, 0.09, abs( eyeInfo.g - shut + 0.03 ) );
    eye.rgb *= 1.0 - 0.4 * edge * min( 1.0, blink * 5.0 );
    sampledDiffuseColor = mix( sampledDiffuseColor, eye, eyeInfo.a );
  }
  diffuseColor *= sampledDiffuseColor;
#endif
`;

/** Draw a material's map through the living eyes. */
export function withEyes<M extends THREE.Material>(material: M, uniforms: EyeUniforms): M {
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${DECLARATIONS}`)
      .replace("#include <map_fragment>", MAP_FRAGMENT);
  };
  material.customProgramCacheKey = () => "ditto-eyes";
  return material;
}

/** Find the eyes in the portrait and fill in the uniforms; false if there is nothing to move. */
export function findEyes(image: HTMLImageElement, points: [number, number, number][], uniforms: EyeUniforms): boolean {
  if (points.length < 468 || !image.naturalWidth) return false;
  const width = Math.min(MAP_SIZE, image.naturalWidth);
  const height = Math.round((width * image.naturalHeight) / image.naturalWidth);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const paint = canvas.getContext("2d", { willReadFrequently: true });
  if (!paint) return false;
  let photo: Uint8ClampedArray;
  try {
    paint.drawImage(image, 0, 0, width, height);
    photo = paint.getImageData(0, 0, width, height).data;
  } catch {
    return false; // an image the page may not read
  }

  // The openings, filled in white.
  paint.fillStyle = "#000";
  paint.fillRect(0, 0, width, height);
  paint.fillStyle = "#fff";
  const rings = EYE_RINGS.map((ring) => ring.map((index) => [points[index][0] * width, points[index][1] * height]));
  for (const ring of rings) {
    paint.beginPath();
    ring.forEach(([x, y], k) => (k ? paint.lineTo(x, y) : paint.moveTo(x, y)));
    paint.closePath();
    paint.fill();
  }
  const opening = paint.getImageData(0, 0, width, height).data;

  // The map, upside down as textures are: its first row is the image's last.
  const map = new Uint8Array(width * height * 4);
  rings.forEach((ring) => {
    const xs = ring.map(([x]) => x);
    const ys = ring.map(([, y]) => y);
    const [x0, x1] = [
      Math.max(0, Math.floor(Math.min(...xs)) - 2),
      Math.min(width - 1, Math.ceil(Math.max(...xs)) + 2),
    ];
    const [y0, y1] = [
      Math.max(0, Math.floor(Math.min(...ys)) - 2),
      Math.min(height - 1, Math.ceil(Math.max(...ys)) + 2),
    ];
    // How thick the lid's edge with its lashes is: a fifth of the opening, at least 2 pixels.
    const edge = Math.max(2, Math.round((Math.max(...ys) - Math.min(...ys)) * 0.2));
    for (let x = x0; x <= x1; x++) {
      let [top, bottom] = [-1, -1];
      for (let y = y0; y <= y1; y++) {
        if (opening[(y * width + x) * 4] > 127) {
          if (top < 0) top = y;
          bottom = y;
        }
      }
      if (top < 0) continue;
      // A blink also covers the upper lid's dark edge just above the opening: the lashes come
      // down with the lid, and no line stays behind where the eye was.
      const lid = Math.max(0, top - edge);
      const tall = bottom - lid + 1;
      for (let y = lid; y <= y1; y++) {
        const inside = opening[(y * width + x) * 4];
        if (y > bottom && !inside) break;
        const at = ((height - 1 - y) * width + x) * 4;
        map[at] = inside;
        map[at + 1] = Math.round(Math.min(1, Math.max(0, (y - lid) / Math.max(1, tall - 1))) * 255);
        map[at + 2] = Math.round(Math.min(1, tall / height / HEIGHT_SCALE) * 255);
        map[at + 3] = y === lid ? 128 : Math.max(inside, y <= bottom ? 255 : 0);
      }
    }
  });
  const texture = new THREE.DataTexture(map, width, height);
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  uniforms.eyeMap.value.dispose();
  uniforms.eyeMap.value = texture;
  uniforms.eyeAspect.value = width / height;

  // Each eye's iris (the one nearest its opening) and the colour of its white.
  rings.forEach((ring, eye) => {
    const cx = ring.reduce((sum, [x]) => sum + x, 0) / ring.length;
    const cy = ring.reduce((sum, [, y]) => sum + y, 0) / ring.length;
    const iris =
      points.length >= 478
        ? IRISES.map((found) => ({
            found,
            d: Math.hypot(points[found.centre][0] * width - cx, points[found.centre][1] * height - cy),
          })).sort((a, b) => a.d - b.d)[0].found
        : null;
    let radius = 0;
    let [ix, iy] = [cx, cy];
    if (iris) {
      [ix, iy] = [points[iris.centre][0] * width, points[iris.centre][1] * height];
      radius =
        iris.edge.reduce(
          (sum, index) => sum + Math.hypot(points[index][0] * width - ix, points[index][1] * height - iy),
          0,
        ) / iris.edge.length;
    }
    const eyeWidth = Math.max(...ring.map(([x]) => x)) - Math.min(...ring.map(([x]) => x));
    if (radius < 2 || radius > eyeWidth / 2 || Math.hypot(ix - cx, iy - cy) > eyeWidth / 2) radius = 0;

    const whites: [number, number, number, number][] = [];
    for (let y = Math.floor(cy - eyeWidth); y <= cy + eyeWidth; y++) {
      for (let x = Math.floor(cx - eyeWidth); x <= cx + eyeWidth; x++) {
        if (x < 0 || y < 0 || x >= width || y >= height) continue;
        const at = (y * width + x) * 4;
        if (opening[at] < 200 || Math.hypot(x - ix, y - iy) < radius * 1.25) continue;
        const [r, g, b] = [photo[at], photo[at + 1], photo[at + 2]];
        whites.push([0.3 * r + 0.59 * g + 0.11 * b, r, g, b]);
      }
    }
    // The brighter part of what is left: the white, not the lashes and the shadows in the corners.
    whites.sort((a, b) => b[0] - a[0]);
    const bright = whites.slice(0, Math.max(1, Math.round(whites.length * 0.4)));
    const mean = [1, 2, 3].map((k) => (bright.length ? bright.reduce((sum, w) => sum + w[k], 0) / bright.length : 200));
    const colour = new THREE.Color().setRGB(mean[0] / 255, mean[1] / 255, mean[2] / 255, THREE.SRGBColorSpace);
    uniforms.scleraColour.value[eye].set(colour.r, colour.g, colour.b);
    uniforms.irisCentre.value[eye].set(ix / width, 1 - iy / height);
    uniforms.irisRadius.value[eye] = radius / height;
  });
  return true;
}

// Where the person in the photo is looking: at you, mostly, with a small glance aside now and
// then, and, when the switch on the face is on, towards the cursor while it moves. Eyes move
// in quick jumps and then hold still. Blinks come every few seconds, sometimes two together,
// often with a glance.
export type Look = { x: number; y: number; active: boolean }; // -1..1 around the face

export function eyeMotion() {
  let [fromX, fromY, toX, toY] = [0, 0, 0, 0];
  let moveStart = -1;
  let nextMove = 1.2;
  let returnAt = Infinity; // when a glance aside comes back
  let blinkStart = -1;
  let nextBlink = 2 + Math.random() * 2;
  let second = false; // a second blink right after the first
  const SACCADE = 0.06;
  const BLINK = 0.24;

  const moveTo = (t: number, x: number, y: number, now: { x: number; y: number }) => {
    [fromX, fromY, toX, toY] = [now.x, now.y, x, y];
    moveStart = t;
    if (Math.hypot(x - now.x, y - now.y) > 0.15 && Math.random() < 0.3 && t > blinkStart + 1) nextBlink = t + 0.02;
  };
  const current = (t: number) => {
    if (moveStart < 0) return { x: toX, y: toY };
    const k = Math.min(1, (t - moveStart) / SACCADE);
    const ease = 1 - (1 - k) ** 3;
    return { x: fromX + (toX - fromX) * ease, y: fromY + (toY - fromY) * ease };
  };

  return {
    /** The iris offset (in iris radii, y up) and how shut the eyes are (0..1). */
    update(t: number, look: Look | null = null) {
      const now = current(t);
      if (look?.active && t > moveStart + 0.25) {
        // Towards the cursor, in small jumps as eyes do, never far from straight ahead.
        const x = Math.max(-0.45, Math.min(0.45, look.x * 0.55));
        const y = Math.max(-0.1, Math.min(0.12, look.y * 0.18));
        if (Math.hypot(x - toX, y - toY) > 0.07) moveTo(t, x, y, now);
        nextMove = t + 1.5 + Math.random() * 1.5;
        returnAt = Infinity;
      } else if (t > returnAt) {
        moveTo(t, (Math.random() - 0.5) * 0.06, (Math.random() - 0.5) * 0.03, now);
        returnAt = Infinity;
        nextMove = t + 1.5 + Math.random() * 2.5;
      } else if (t > nextMove) {
        if (Math.random() < 0.3) {
          // A glance aside, held for a moment.
          const side = Math.random() < 0.5 ? -1 : 1;
          moveTo(t, side * (0.14 + Math.random() * 0.1), (Math.random() - 0.4) * 0.05, now);
          returnAt = t + 0.6 + Math.random() * 0.8;
        } else {
          moveTo(t, (Math.random() - 0.5) * 0.08, (Math.random() - 0.5) * 0.04, now);
        }
        nextMove = t + 1.2 + Math.random() * 2.8;
      }

      let shut = 0;
      if (t >= nextBlink && blinkStart < nextBlink) blinkStart = t;
      if (blinkStart >= 0 && t - blinkStart < BLINK) {
        const k = t - blinkStart;
        shut = k < 0.07 ? k / 0.07 : k < 0.1 ? 1 : 1 - (k - 0.1) / (BLINK - 0.1);
        shut = shut * shut * (3 - 2 * shut);
      } else if (blinkStart >= 0 && t - blinkStart >= BLINK && blinkStart >= nextBlink) {
        second = !second && Math.random() < 0.15;
        nextBlink = t + (second ? 0.12 : 2.8 + Math.random() * 3.7);
      }
      const at = current(t);
      return { x: at.x, y: at.y, blink: shut };
    },
    /** Whether something moves fast now: a jump of the eyes or a blink. */
    busy(t: number) {
      return (moveStart >= 0 && t - moveStart < SACCADE + 0.02) || (blinkStart >= 0 && t - blinkStart < BLINK);
    },
  };
}

/** Where the pointer is around an element, and whether it moved in the last moments. */
export function followPointer(element: HTMLElement) {
  let [x, y, at] = [0, 0, -Infinity];
  const onMove = (event: PointerEvent) => {
    const box = element.getBoundingClientRect();
    const reach = Math.max(box.width, 240) * 1.6;
    x = Math.max(-1, Math.min(1, (event.clientX - (box.left + box.width / 2)) / reach));
    y = Math.max(-1, Math.min(1, -(event.clientY - (box.top + box.height * 0.42)) / reach));
    at = performance.now();
  };
  window.addEventListener("pointermove", onMove, { passive: true });
  return {
    look: (): Look => ({ x, y, active: performance.now() - at < 2500 }),
    stop: () => window.removeEventListener("pointermove", onMove),
  };
}

/** Set the uniforms from the motion: the offset in the texture's own units. */
export function applyLook(uniforms: EyeUniforms, gazeX: number, gazeY: number, blink: number) {
  const found = uniforms.irisRadius.value.filter((radius) => radius > 0);
  const radius = found.length ? found.reduce((sum, r) => sum + r, 0) / found.length : 0;
  uniforms.gaze.value.set((gazeX * radius) / uniforms.eyeAspect.value, gazeY * radius);
  uniforms.blink.value = blink;
}
