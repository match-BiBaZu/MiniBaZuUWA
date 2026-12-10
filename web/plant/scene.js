import * as THREE from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {GLTFLoader} from "three/addons/loaders/GLTFLoader.js";
import boardA from "./charuco-a.png";
import boardB from "./charuco-b.png";

const UNIT_Y = new THREE.Vector3(0, 1, 0);
const vector = coordinates => new THREE.Vector3(...coordinates);
const airOn = new THREE.Color(0x16dfab);
const valveId = index => `valve-${index + 1}`;
const charucoPatterns = {a: boardA, b: boardB};

function tube(start, end, radius, material) {
  const direction = end.clone().sub(start);
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, direction.length(), 10), material);
  mesh.position.copy(start).lerp(end, .5);
  mesh.quaternion.setFromUnitVectors(UNIT_Y, direction.normalize());
  return mesh;
}

async function charucoPaper({node, pattern, corners}) {
  const texture = await new THREE.TextureLoader().loadAsync(charucoPatterns[pattern]);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(corners.flat(), 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
  geometry.setIndex([0, 1, 2, 0, 2, 3]);
  const paper = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({map: texture, toneMapped: false}));
  paper.name = `${node}_Paper`;
  return paper;
}

function localMaterials(node) {
  const surfaces = [];
  node.traverse(mesh => {
    if (!mesh.isMesh) return;
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    const copies = materials.map(original => original.clone());
    mesh.material = Array.isArray(mesh.material) ? copies : copies[0];
    for (const surface of copies) {
      surfaces.push({surface, color: surface.color.clone(), emissive: surface.emissive?.clone(),
        intensity: surface.emissiveIntensity});
    }
  });
  return surfaces;
}

function highlightPneumatic(part, active) {
  for (const {surface, color, emissive, intensity} of part.surfaces) {
    surface.color.copy(color);
    if (active) surface.color.lerp(airOn, .77);
    if (emissive) {
      surface.emissive.copy(active ? airOn : emissive);
      surface.emissiveIntensity = active ? .7 : intensity;
    }
  }
}

function valveHighlights(bank, centers) {
  if (!bank || centers.length < 2) return [];
  const axis = centers[1].clone().sub(centers[0]).normalize();
  const cuts = centers.slice(1).map((center, index) => center.clone().lerp(centers[index], .5));
  return centers.map((_, index) => {
    const clippingPlanes = [];
    if (index > 0) {
      clippingPlanes.push(new THREE.Plane().setFromNormalAndCoplanarPoint(axis, cuts[index - 1]));
    }
    if (index < cuts.length) {
      clippingPlanes.push(new THREE.Plane().setFromNormalAndCoplanarPoint(axis.clone().negate(), cuts[index]));
    }
    const material = new THREE.MeshStandardMaterial({color: airOn, emissive: airOn, emissiveIntensity: .7,
      clippingPlanes, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1});
    const section = new THREE.Group();
    bank.traverse(mesh => {
      if (!mesh.isMesh) return;
      const overlay = new THREE.Mesh(mesh.geometry, material);
      overlay.matrix.copy(mesh.matrixWorld);
      overlay.matrixAutoUpdate = false;
      section.add(overlay);
    });
    section.visible = false;
    return section;
  });
}

export async function mountScene(viewport, select) {
  const [gltf, geometry] = await Promise.all([
    new GLTFLoader().loadAsync("/plant/conveyor.glb"),
    fetch("/plant/geometry.json").then(response => {
      if (!response.ok) throw new Error("Missing CAD interaction points");
      return response.json();
    }),
  ]);
  const model = gltf.scene;
  function cadNode(name) {
    const node = model.getObjectByName(name);
    if (!node) throw new Error(`Missing CAD node ${name}`);
    return node;
  }
  const scene = new THREE.Scene();
  scene.add(model);
  const boards = await Promise.all((geometry.charuco ?? []).map(charucoPaper));
  for (const board of boards) scene.add(board);
  scene.add(new THREE.HemisphereLight(0xe4f5ff, 0x647287, 2.1));
  const key = new THREE.DirectionalLight(0xfff9ef, 2.45);
  key.position.set(1, 1.6, 1);
  const fill = new THREE.DirectionalLight(0xb5ddff, 1.45);
  fill.position.set(-1, .8, -1.2);
  scene.add(key, fill);
  model.updateMatrixWorld(true);

  const bounds = new THREE.Box3().setFromObject(model, true);
  if (bounds.isEmpty()) throw new Error("The conveyor model is empty");
  const sphere = bounds.getBoundingSphere(new THREE.Sphere());
  const grid = new THREE.GridHelper(sphere.radius * 4.8, 22, 0x4b657d, 0x344b5d);
  grid.position.set(sphere.center.x, bounds.min.y - .003, sphere.center.z);
  grid.material.transparent = true;
  grid.material.opacity = .48;
  scene.add(grid);

  const sensors = geometry.sensors.map(({node: name, beam}) => {
    const node = cadNode(name);
    const material = new THREE.MeshBasicMaterial({transparent: true, depthWrite: false});
    const beamLine = tube(vector(beam[0]), vector(beam[1]), .0018, material);
    const indicator = new THREE.Mesh(
      new THREE.SphereGeometry(.003, 12, 8),
      new THREE.MeshBasicMaterial({transparent: true, depthWrite: false, depthTest: false}),
    );
    indicator.position.copy(vector(beam[0]));
    indicator.renderOrder = 2;
    scene.add(beamLine, indicator);
    return {name, node, material, indicator, surfaces: localMaterials(node)};
  });

  const marker = new THREE.MeshBasicMaterial({color: 0x4dfadb});
  const rollers = geometry.rollers.map(({node: name, axis: direction, pivot, mark}) => {
    const node = cadNode(name);
    if (node.getWorldPosition(new THREE.Vector3()).distanceTo(vector(pivot)) > .001) {
      throw new Error(`Roller pivot differs from CAD origin for ${name}`);
    }
    const inverseParent = node.parent.matrixWorld.clone().invert();
    const worldAxis = vector(direction);
    const axis = worldAxis.clone().transformDirection(inverseParent);
    const indicator = tube(node.worldToLocal(vector(mark[0])), node.worldToLocal(vector(mark[1])), .0013, marker);
    indicator.visible = false;
    node.add(indicator);
    return {node, axis, worldAxis, indicator};
  });

  function pneumaticPart(name) {
    const node = cadNode(name);
    return {name, node, surfaces: localMaterials(node)};
  }
  const nozzleNames = geometry.pneumatics?.nozzles ?? [];
  const nozzles = nozzleNames.map(pneumaticPart);
  const valveBank = geometry.pneumatics ? cadNode(geometry.pneumatics.valveBank) : null;
  const valves = valveHighlights(valveBank, (geometry.pneumatics?.valveCenters ?? []).map(vector));
  for (const valve of valves) scene.add(valve);
  const pneumaticBounds = new THREE.Box3();
  if (valveBank) {
    pneumaticBounds.expandByObject(valveBank, true);
    for (const {node} of nozzles) pneumaticBounds.expandByObject(node, true);
  }
  let nozzleChannels = new Map();

  const selection = new THREE.BoxHelper(sensors[0].node, 0x4de3c4);
  selection.visible = false;
  scene.add(selection);

  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  renderer.localClippingEnabled = true;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.6));
  renderer.domElement.setAttribute("aria-label", "Interactive CAD model of the MiniBaZu conveyor");
  viewport.append(renderer.domElement);
  const camera = new THREE.PerspectiveCamera(37, 1, sphere.radius * .055, sphere.radius * 25);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.minDistance = sphere.radius * .12;
  controls.maxDistance = sphere.radius * 12;

  let dirty = true;
  let moving = false;
  let last = 0;
  function frame(target, direction) {
    const halfFov = THREE.MathUtils.degToRad(camera.fov / 2);
    const fit = Math.sin(Math.min(halfFov, Math.atan(Math.tan(halfFov) * camera.aspect)));
    const distance = Math.min(controls.maxDistance, target.radius * 1.12 / fit);
    controls.target.copy(target.center);
    camera.position.copy(target.center).add(direction.normalize().multiplyScalar(distance));
    controls.update();
    dirty = true;
  }

  function reset() {
    frame(sphere, new THREE.Vector3(.45, 1.45, 1.15));
  }

  function focusPneumatics() {
    if (pneumaticBounds.isEmpty()) return;
    const target = pneumaticBounds.getBoundingSphere(new THREE.Sphere());
    // The nozzles face the slide from underneath the front frame.
    frame(target, new THREE.Vector3(1, -.65, -1));
  }

  function resize() {
    const {clientWidth: width, clientHeight: height} = viewport;
    if (!width || !height) return;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    dirty = true;
  }
  new ResizeObserver(resize).observe(viewport);
  resize();
  reset();
  controls.addEventListener("change", () => {dirty = true;});

  const raycaster = new THREE.Raycaster();
  const pickable = new Map([
    ...sensors.map(({name, node}) => [node, name]),
    ...rollers.map(({node}) => [node, "drive"]),
    ...nozzles.map(({name, node}) => [node, name]),
  ]);
  let down = null;
  renderer.domElement.addEventListener("pointerdown", event => {
    down = event.isPrimary && event.button === 0 ? [event.clientX, event.clientY] : null;
  });
  renderer.domElement.addEventListener("pointercancel", () => {down = null;});
  renderer.domElement.addEventListener("pointerup", event => {
    if (!down || !event.isPrimary) return;
    const [x, y] = down;
    down = null;
    if (Math.hypot(event.clientX - x, event.clientY - y) > 5) return;
    const frame = renderer.domElement.getBoundingClientRect();
    raycaster.setFromCamera(new THREE.Vector2(
      (event.clientX - frame.left) / frame.width * 2 - 1,
      1 - (event.clientY - frame.top) / frame.height * 2,
    ), camera);
    const hit = raycaster.intersectObject(model, true)[0];
    for (let node = hit?.object; node; node = node.parent) {
      if (pickable.has(node)) {
        const part = pickable.get(node);
        select(nozzleChannels.get(part) ?? part);
        break;
      }
    }
  });

  const delta = new THREE.Quaternion();
  function animate(now) {
    const seconds = last ? Math.min((now - last) / 1000, .05) : 0;
    last = now;
    controls.update();
    if (moving) {
      for (const {node, axis, worldAxis} of rollers) {
        const orientation = Math.sign(worldAxis.dot(rollers[0].worldAxis));
        node.quaternion.premultiply(delta.setFromAxisAngle(axis, seconds * 1.65 * orientation));
      }
    }
    if (dirty || moving) {
      if (selection.visible) selection.update();
      renderer.render(scene, camera);
      dirty = false;
    }
  }
  renderer.setAnimationLoop(animate);

  function show(states, selected, animateMotion, nozzleOrder = nozzleNames) {
    for (const {name, material, indicator, surfaces} of sensors) {
      const state = states.get(name)?.state;
      material.color.set(state === "clear" ? 0xff454d : state === "blocked" ? 0xa8b3c0 : 0x678197);
      material.opacity = state === "clear" ? .95 : state === "blocked" ? .64 : .23;
      indicator.material.color.copy(material.color);
      indicator.material.opacity = Math.min(1, material.opacity + .14);
      for (const {surface, emissive, intensity} of surfaces) {
        if (!emissive) continue;
        surface.emissive.copy(emissive);
        if (state === "blocked") surface.emissive.set(0xe39326);
        surface.emissiveIntensity = state === "blocked" ? .85 : intensity;
      }
    }
    nozzleChannels = new Map(nozzleOrder.map((name, index) => [name, valveId(index)]));
    for (const nozzle of nozzles) {
      const active = states.get(nozzleChannels.get(nozzle.name))?.active === true;
      highlightPneumatic(nozzle, active);
    }
    valves.forEach((valve, index) => {valve.visible = states.get(valveId(index))?.active === true;});
    moving = animateMotion && states.get("drive")?.active === true;
    for (const {indicator} of rollers) indicator.visible = moving;
    const focus = sensors.find(sensor => sensor.name === selected)?.node ??
      nozzles.find(nozzle => nozzleChannels.get(nozzle.name) === selected)?.node ??
      (selected === "drive" ? rollers[0].node : null);
    selection.visible = focus !== null;
    if (focus) selection.setFromObject(focus);
    dirty = true;
  }

  return {reset, show, focusPneumatics, nozzleNames};
}
