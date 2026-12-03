// world.js — the fixed world of La Oficina, its one-point projection, and
// the places in it (desk slots, points of interest, the walk lane).
//
// Every other module draws in WORLD units (px of a 3200 x 1400 world that the
// stage scales to the viewport). Room geometry is authored in metres:
//   X  lateral, 0 at the vanishing point, negative to the left
//   Y  height above the floor
//   Z  depth, 0 on the glass (back) wall, growing toward the camera
// project() turns metres into world px. Faces that point at the camera are
// plain scaled rectangles; only tops, bottoms and sides converge on VP.

export const WORLD = { w: 3200, h: 1300 };

/** World px per metre on the back-wall plane (Z = 0). */
export const PPM = 270;

/** Camera, in metres: eye height above the floor, distance to the glass. */
export const CAMERA = { height: 1.75, dist: 10 };

/** Back-wall base line (floor meets glass), in world px. */
export const BASE_Y = 990;

/** The floor band in world px: from the foot of the glass to the bottom edge. */
export const FLOOR = { y0: BASE_Y, y1: WORLD.h };

/** Vanishing point. Its y is the room's horizon (eye level). */
export const VP = { x: WORLD.w / 2, y: BASE_Y - CAMERA.height * PPM }; // y = 517.5

/** The room box, in metres. `front` is how far the floor runs toward us. */
export const ROOM = { left: -4.8, right: 4.8, height: 3.0, front: 4.1 };

/** Scale of anything standing at depth z, relative to the back wall. */
export function scaleAtDepth(z) {
  return CAMERA.dist / (CAMERA.dist - z);
}

/** Metres -> world px. Returns [x, y, s]. */
export function project(x, y, z) {
  const s = scaleAtDepth(z);
  return [VP.x + x * PPM * s, VP.y - (y - CAMERA.height) * PPM * s, s];
}

/** Scale of something whose feet touch the floor at world y. Linear in y. */
export function scaleAtY(sy) {
  return (sy - VP.y) / (BASE_Y - VP.y);
}

/** Floor world y -> depth in metres. */
export function depthAtY(sy) {
  return CAMERA.dist * (1 - 1 / scaleAtY(sy));
}

/** World px on the floor -> metres {x, z}. */
export function toFloor(sx, sy) {
  const s = scaleAtY(sy);
  return { x: (sx - VP.x) / (PPM * s), z: CAMERA.dist * (1 - 1 / s) };
}

/** The glass wall's rectangle in world px (the sky canvas covers exactly this). */
const [gx0, gy0] = project(ROOM.left, ROOM.height, 0);
const [gx1, gy1] = project(ROOM.right, 0, 0);
export const GLASS = { x0: gx0, y0: gy0, x1: gx1, y1: gy1, w: gx1 - gx0, h: gy1 - gy0 };

/**
 * Where the sea horizon is painted. Physically it would sit on VP.y; it is
 * drawn a little lower so the sky gets more of the glass above the monitors.
 */
export const SEA_Y = VP.y + 44;

// ---------------------------------------------------------------------------
// Desks. Five slots facing the glass, the three agents in the middle so the
// first view (and a phone) lands on them. Vacant desks wait for the
// inventory and health agents. Metres: x is the desk's centre.

export const DESK = { width: 0.95, depth: 0.6, height: 0.75, z0: 0.14, seatZ: 1.04, seatY: 0.48 };

/** The low stone ledge along the foot of the glass (metres). */
export const LEDGE = { h: 0.1, z0: -0.02, z1: 0.12 };

export const DESK_SLOTS = [
  { id: 'inventory', x: -2.04, vacant: true, poi: 'desk.vacant1' },
  { id: 'erwin', x: -1.02, poi: 'desk.erwin' },
  { id: 'joy', x: 0, poi: 'desk.joy' },
  { id: 'ymir', x: 1.02, poi: 'desk.ymir' },
  { id: 'health', x: 2.04, vacant: true, poi: 'desk.vacant2' },
];

// Furniture footprints shared by room.js and the POIs (metres).
export const LAYOUT = {
  fridge: { x0: -4.8, x1: -4.16, z0: 0.12, z1: 0.8, h: 1.78 },
  counter: { x0: -4.16, x1: -2.98, z0: 0.12, z1: 0.72, h: 0.9 },
  door: { z0: 0.86, z1: 1.76, h: 2.12 },           // on the left side wall
  nook: { x0: 2.55, x1: 3.78 },                    // open glass behind the sofa
  bookshelf: { x0: 3.82, x1: 4.8, z0: 0.12, z1: 0.46, h: 2.3 },
  sofa: { x0: 2.86, x1: 4.42, z0: 1.18, z1: 1.98 },
  rug: { x0: 2.5, x1: 4.75, z0: 1.7, z1: 3.3 },
  lamp: { x: 4.6, z: 1.55 },
  fig: { x: -2.74, z: 0.36 },
};

// ---------------------------------------------------------------------------
// Points of interest. Each is where a character's feet go, with the view it
// shows while there: 'back' (facing the glass), 'front' (facing us), 'left',
// 'right'. `pose` hints what chunk 3 should play there.

function poi(name, x, z, face, pose, extra = {}) {
  const [px, py, s] = project(x, 0, z);
  return { name, x: px, y: py, s, mx: x, mz: z, face, pose, ...extra };
}

export const POI = {};
function add(p) { POI[p.name] = p; }

for (const d of DESK_SLOTS) {
  add(poi(d.poi, d.x, DESK.seatZ, 'back', 'sit', { desk: d.id, vacant: !!d.vacant }));
}
add(poi('fridge', -4.48, 1.15, 'back', 'open-fridge'));
add(poi('coffee', -3.3, 1.02, 'back', 'make-coffee'));
add(poi('sink', -3.82, 1.02, 'back', 'wash'));
add(poi('window.1', 3.36, 0.52, 'back', 'look-out'));
add(poi('window.2', -2.74, 0.95, 'back', 'look-out'));
add(poi('window.3', 0.5, 2.05, 'back', 'look-out'));
add(poi('plants.fig', -2.5, 0.8, 'left', 'water'));
add(poi('plants.ledge', 2.82, 0.45, 'back', 'water'));
add(poi('plants.pothos', 3.1, 0.82, 'back', 'water'));
add(poi('bookshelf', 4.2, 0.8, 'back', 'browse'));
add(poi('sofa', 3.62, 1.58, 'front', 'sit-sofa'));
add(poi('door', -4.52, 1.32, 'left', 'arrive'));

/** POI names that share a prefix: poisIn('window') -> [POI['window.1'], ...]. */
export function poisIn(prefix) {
  return Object.values(POI).filter((p) => p.name === prefix || p.name.startsWith(prefix + '.'));
}

/** The walk lane: a band of floor kept clear for walking between POIs. */
const laneZ = 2.15;
const [, laneY, laneS] = project(0, 0, laneZ);
export const WALK = {
  z: laneZ,
  zMin: 1.95,
  zMax: 2.5,
  y: laneY,
  yMin: project(0, 0, 1.95)[1],
  yMax: project(0, 0, 2.5)[1],
  s: laneS,
  xMin: project(-4.3, 0, laneZ)[0],
  xMax: project(4.3, 0, laneZ)[0],
};

/** Standing height of a character, metres (about four heads). */
export const CHARACTER_HEIGHT = 1.5;
