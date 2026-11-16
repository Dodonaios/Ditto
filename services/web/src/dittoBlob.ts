// Ditto in 3D, for the face scene: the Pokémon the project is named after, as a fan homage
// drawn here by hand (see Ditto.tsx). A lumpy, soft blob with dot eyes and a small smile.
// It wobbles, and when the twin opens it flattens into the shape of the face and fades,
// while the face appears in its place.
import * as THREE from "three";

const BODY = 0xc9a3de;
const INK = 0x24162e;
const SIZE = 0.46; // the blob is built about 2.5 wide; this brings it to about the face's width

export type DittoBlob = {
  group: THREE.Group;
  // Wobble while waiting; `still` for reduced motion.
  wobble: (t: number, still: boolean) => void;
  // 0: Ditto. 1: flattened into the face's outline (half width, half height) and gone.
  morph: (k: number, halfWidth: number, halfHeight: number) => void;
  dispose: () => void;
};

// A point of the unit sphere moved onto Ditto's body: wider than tall, lumpy around, two soft
// bumps on top, and a base that spreads a little and sits flat. The lumps fade out towards the
// top and bottom of the sphere, where "around" has no meaning and would leave a crease.
function body(x: number, y: number, z: number): [number, number, number] {
  const around = Math.atan2(z, x);
  const side = Math.sqrt(x * x + z * z);
  const lumps = 1 + side * (0.08 * Math.sin(3 * around + 0.6) + 0.05 * Math.sin(5 * around + 1.3));
  let height = y * 0.82;
  if (y > 0) height *= 1 + 0.3 * Math.max(0, Math.sin(2 * around + 2.2)) * y * side;
  const spread = y < -0.15 ? 1 + 0.22 * (-0.15 - y) : 1;
  if (height < -0.52) height = -0.52 + (height + 0.52) * 0.25;
  return [x * 1.25 * lumps * spread, height, z * 0.8 * lumps * spread];
}

export function createDitto(): DittoBlob {
  const geometry = new THREE.SphereGeometry(1, 64, 40);
  const position = geometry.attributes.position as THREE.BufferAttribute;
  const shape = new Float32Array(position.count * 3);
  for (let i = 0; i < position.count; i++) {
    const [x, y, z] = body(position.getX(i), position.getY(i), position.getZ(i));
    shape.set([x, y, z], i * 3);
    position.setXYZ(i, x, y, z);
  }
  geometry.computeVertexNormals();

  const skin = new THREE.MeshStandardMaterial({
    color: BODY,
    roughness: 0.55,
    metalness: 0,
    emissive: 0xffffff,
    emissiveIntensity: 0,
    transparent: true,
  });
  const ink = new THREE.MeshBasicMaterial({ color: INK, transparent: true });

  const blob = new THREE.Mesh(geometry, skin);
  const eyes = [-0.22, 0.24].map((x) => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.045, 16, 12), ink);
    eye.position.set(x, 0.1, 0.755);
    eye.scale.set(1, 1.15, 0.5);
    return eye;
  });
  const smile = new THREE.Mesh(
    new THREE.TubeGeometry(
      new THREE.QuadraticBezierCurve3(
        new THREE.Vector3(-0.13, -0.1, 0.75),
        new THREE.Vector3(0.02, -0.2, 0.78),
        new THREE.Vector3(0.15, -0.08, 0.75),
      ),
      20,
      0.014,
      8,
    ),
    ink,
  );

  const group = new THREE.Group();
  group.add(blob, ...eyes, smile);
  group.scale.setScalar(SIZE);
  group.position.set(0, -0.05, 0.3);

  const lights = [new THREE.HemisphereLight(0xffffff, 0x2a2840, 1.2), new THREE.DirectionalLight(0xffffff, 1.4)];
  lights[1].position.set(-1.5, 2, 3);
  group.add(...lights);

  return {
    group,
    wobble(t, still) {
      if (still) {
        group.scale.setScalar(SIZE);
        group.rotation.set(0, 0, 0);
        return;
      }
      const beat = Math.sin(t * 6.5);
      group.scale.set(SIZE * (1 + 0.06 * beat), SIZE * (1 - 0.07 * beat), SIZE);
      group.rotation.z = 0.06 * Math.sin(t * 3.2);
      group.rotation.y = 0.12 * Math.sin(t * 1.6);
    },
    morph(k, halfWidth, halfHeight) {
      // From the first moment of the change Ditto stops wobbling, so it lands on the face exactly.
      if (k > 0) {
        group.scale.setScalar(SIZE);
        group.rotation.set(0, 0, 0);
      }
      // Every point slides towards the same direction on a thin oval the size of the face.
      for (let i = 0; i < position.count; i++) {
        const [x, y, z] = [shape[i * 3], shape[i * 3 + 1], shape[i * 3 + 2]];
        const tx = ((x / 1.25) * halfWidth) / SIZE;
        const ty = ((y / 0.82) * halfHeight) / SIZE;
        const tz = (z * 0.12) / SIZE;
        position.setXYZ(i, x + (tx - x) * k, y + (ty - y) * k, z + (tz - z) * k);
      }
      position.needsUpdate = true;
      geometry.computeVertexNormals();
      skin.opacity = 1 - k;
      skin.emissiveIntensity = 0.7 * Math.sin(Math.PI * Math.min(1, k * 1.2));
      ink.opacity = Math.max(0, 1 - 2.5 * k);
      group.visible = k < 1;
    },
    dispose() {
      geometry.dispose();
      skin.dispose();
      ink.dispose();
      eyes.forEach((eye) => eye.geometry.dispose());
      smile.geometry.dispose();
    },
  };
}
