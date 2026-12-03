// agent-art.js — the characters' drawings for the standing views and the
// front and side faces, the things they hold and the emote bubbles.
//
// Same rules as the room (STYLE.md): warm ink outlines, flat fill, one cool
// cel shade, a highlight. Local units, 270 per metre, HIP space (see
// agent-motion.js). The seated back view lives in agents.js (`backParts`),
// untouched since the style frame; the standing back view reuses its torso
// and head.
//
// Same-screen-side convention: armR / legR / Joy's pencil are always on +x
// (the viewer's right) in front and back views, so one pose reads the same
// from both sides. In the side view (facing right) 'R' is the NEAR limb.

import { INK, n, path, ellipse, circle, line, rr } from './util.js';

/** A tapered capsule from (x1,y1) radius r1 to (x2,y2) radius r2. */
export function capsule(x1, y1, x2, y2, r1, r2) {
  const a = Math.atan2(y2 - y1, x2 - x1);
  const nx = -Math.sin(a), ny = Math.cos(a);
  return `M${n(x1 + nx * r1)},${n(y1 + ny * r1)}L${n(x2 + nx * r2)},${n(y2 + ny * r2)}A${n(r2)},${n(r2)} 0 0 0 ${n(x2 - nx * r2)},${n(y2 - ny * r2)}L${n(x1 - nx * r1)},${n(y1 - ny * r1)}A${n(r1)},${n(r1)} 0 0 0 ${n(x1 + nx * r1)},${n(y1 + ny * r1)}Z`;
}

export const TORSO = 'M-12,-128C-28,-127 -45,-124 -51,-113C-55,-104 -52,-80 -46,-56C-43,-40 -46,-18 -46,-2L46,-2C46,-18 43,-40 46,-56C52,-80 55,-104 51,-113C45,-124 28,-127 12,-128Z';
const SIDE_TORSO = 'M-4,-130C-16,-130 -25,-125 -27,-114C-30,-98 -28,-78 -26,-58C-25,-40 -27,-20 -27,-2H25C25,-20 22,-40 22,-56C23,-74 30,-94 28,-112C26,-124 14,-130 4,-130Z';
const FACE = 'M-47,-192C-47,-222 -26,-244 0,-244C26,-244 47,-222 47,-192C47,-172 43,-159 33,-150C24,-143 12,-139 0,-139C-12,-139 -24,-143 -33,-150C-43,-159 -47,-172 -47,-192Z';
const FACE_SIDE = 'M-44,-194C-44,-224 -22,-245 6,-245C32,-245 47,-226 48,-202C49,-194 48,-188 50,-182C52,-176 55,-171 53,-167C51,-165 48,-165 48,-161C48,-155 46,-150 42,-146C36,-141 28,-140 20,-142C10,-144 2,-147 -6,-150C-28,-156 -44,-172 -44,-194Z';

const NONE = { stroke: 'none' };
const shade = (op = 0.45) => ({ stroke: 'none', opacity: op });
const strokeOnly = (stroke, w) => ({ stroke, 'stroke-width': w });

// ---------------------------------------------------------------------------
// Pivots (hip space)

const FB = {
  hip: [0, -2], waist: [0, -46], neck: [0, -128], crown: [0, -200],
  shoulderL: [-46, -114], shoulderR: [46, -114],
  elbowL: [-56, -58], elbowR: [56, -58],
  wristL: [-58, -4], wristR: [58, -4], handR: [58, 7],
  hipL: [-20, -6], hipR: [20, -6], kneeL: [-20, 76], kneeR: [20, 76], ankleL: [-20, 152], ankleR: [20, 152],
};
// Seated on the sofa, seen from the front: the thighs run toward us, so they
// foreshorten to a short lap with the knees just below the hips; the shins
// hang straight down to the floor (sole ~120 below the hip). Numbers from the
// sofa's geometry: SOFA_HIP and SOFA_KNEE_Z in behavior.js.
const FB_SEAT = { ...FB, hipL: [-22, -4], hipR: [22, -4], kneeL: [-26, 22], kneeR: [26, 22], ankleL: [-24, 106], ankleR: [24, 106] };
const SIDE = {
  hip: [0, -2], waist: [0, -46], neck: [4, -128], crown: [-6, -200],
  shoulderL: [-3, -112], shoulderR: [2, -112],
  elbowL: [-5, -56], elbowR: [0, -56],
  wristL: [-3, 0], wristR: [2, 0], handR: [2, 11],
  hipL: [-5, -6], hipR: [2, -6], kneeL: [-5, 76], kneeR: [2, 76], ankleL: [-5, 152], ankleR: [2, 152],
};

// ---------------------------------------------------------------------------
// Limbs

/** Upper and lower arm hanging from S through E to W (`side` -1/+1 picks the outer edge). */
function armArt(L, P, k, side, far) {
  const S = P[`shoulder${k}`], E = P[`elbow${k}`], W = P[`wrist${k}`];
  const sleeve = far ? L.sleeveShade : L.sleeve;
  const skin = far ? L.skinShade : L.skin;
  const foreFill = L.forearm === 'skin' ? skin : sleeve;
  let up = path(capsule(S[0], S[1], E[0], E[1], 13, 10.5), sleeve);
  if (!far) up += path(capsule(S[0] + side * 4, S[1] + 6, E[0] + side * 3, E[1], 7, 5.5), L.sleeveShade, shade());
  if (L.forearm === 'skin') {
    const bx = S[0] + (E[0] - S[0]) * 0.82, by = S[1] + (E[1] - S[1]) * 0.82;
    up += path(capsule(bx, by, E[0] + (E[0] - S[0]) * 0.1, E[1] + (E[1] - S[1]) * 0.1, 12, 11.5), sleeve, { 'stroke-width': 2 });
    up += line(bx - 9, by + 4, bx + 9, by + 2, L.sleeveShade, strokeOnly(L.sleeveShade, 1.4));
  }
  let lo = path(capsule(E[0], E[1], W[0], W[1], 10, 8), foreFill);
  if (L.forearm === 'sleeve') {
    lo += path(capsule(E[0] + (W[0] - E[0]) * 0.78, E[1] + (W[1] - E[1]) * 0.78, W[0], W[1] - 1, 9, 8.6), far ? L.sleeve : L.sleeveShade, { 'stroke-width': 1.6 });
  } else if (!far) {
    lo += path(capsule(E[0] + side * 3, E[1] + 2, W[0] + side * 2, W[1] - 6, 5, 4), L.skinShade, shade(0.35));
  }
  lo += ellipse(W[0], W[1] + 9, 7.6, 9.6, skin, { 'stroke-width': 2 });
  lo += path(`M${n(W[0] - side * 4.5)},${n(W[1] + 5)}q${n(-side * 3)},5 ${n(-side * 1)},10`, 'none', strokeOnly(far ? L.skinShade : L.skinShade, 1.3));
  return { up, lo };
}

function shoe(L, A, view, far) {
  const [x, y] = A;
  const col = far ? L.shoeShade : L.shoe;
  if (view === 'side') {
    let s = path(`M${x - 10},${y - 4}C${x - 13},${y + 6} ${x - 12},${y + 15} ${x - 6},${y + 16}H${x + 22}C${x + 29},${y + 16} ${x + 29},${y + 7} ${x + 21},${y + 4}C${x + 12},${y + 2} ${x + 8},${y - 2} ${x + 6},${y - 6}Z`, col);
    s += path(`M${x - 11},${y + 13}H${x + 26}`, 'none', strokeOnly(L.sole, 2.6));
    if (!far) s += path(`M${x + 9},${y + 3}C${x + 14},${y + 4} ${x + 18},${y + 6} ${x + 21},${y + 8}`, 'none', strokeOnly(L.shoeHi, 1.8));
    if (L.legwear === 'skirt') s += path(`M${x - 6},${y + 1}L${x + 8},${y - 1}`, 'none', strokeOnly(L.sole, 2));
    return s;
  }
  let s = path(`M${x - 12},${y - 2}C${x - 15},${y + 8} ${x - 13},${y + 16} ${x - 3},${y + 16}H${x + 3}C${x + 13},${y + 16} ${x + 15},${y + 8} ${x + 12},${y - 2}Z`, col);
  s += path(`M${x - 13},${y + 12}C${x - 6},${y + 15} ${x + 6},${y + 15} ${x + 13},${y + 12}`, 'none', strokeOnly(L.sole, 2.2));
  if (view === 'front') s += ellipse(x - 3, y + 6, 4, 2.4, L.shoeHi, shade(0.85));
  if (L.legwear === 'skirt') s += path(`M${x - 11},${y + 3}H${x + 11}`, 'none', strokeOnly(L.sole, 2));
  return s;
}

/** Thigh, shin and foot of one leg. `lap`: seated, seen from the front (a short, wide thigh). */
function legArt(L, P, k, view, { far = false, lap = false } = {}) {
  const side = k === 'L' ? -1 : 1;
  const H = P[`hip${k}`], K = P[`knee${k}`], A = P[`ankle${k}`];
  const trousers = L.legwear === 'trousers';
  const col = far ? (trousers ? L.pantsShade : L.tightsShade) : trousers ? L.pants : L.tights;
  const sh = trousers ? L.pantsShade : L.tightsShade;
  const ox = view === 'side' ? -1 : side;
  let thigh = path(capsule(H[0], H[1], K[0], K[1], lap ? 19 : 16.5, lap ? 17.5 : 13), col);
  if (!far) thigh += path(capsule(H[0] + ox * 7, H[1] + 6, K[0] + ox * 6, K[1] - 4, 7, 5), sh, shade(0.4));
  if (lap) thigh += ellipse(K[0] - side * 2, K[1] - 6, 9, 5, '#ffffff', shade(0.22));
  let shin;
  if (trousers) {
    shin = path(capsule(K[0], K[1], A[0], A[1] + 2, 13, 11.8), col);
    if (!far) shin += path(capsule(K[0] + ox * 6, K[1] + 4, A[0] + ox * 6, A[1] - 4, 5, 4), sh, shade(0.4));
    shin += path(`M${A[0] - 11},${A[1] + 2}C${A[0] - 4},${A[1] + 5} ${A[0] + 4},${A[1] + 5} ${A[0] + 11},${A[1] + 2}`, 'none', strokeOnly(sh, 1.4));
  } else {
    shin = path(capsule(K[0], K[1], A[0], A[1] - 8, 12, 9), col);
    if (!far) shin += path(`M${K[0] - ox * 4},${K[1] + 8}L${A[0] - ox * 3},${A[1] - 14}`, 'none', strokeOnly('#8a7fa6', 2.2));
  }
  return { thigh, shin, foot: shoe(L, A, view, far) };
}

function pelvisArt(L, view, lap) {
  if (L.legwear !== 'trousers') return '';
  if (lap) return path('M-44,-16H44C46,-2 45,10 42,20H-42C-45,10 -46,-2 -44,-16Z', L.pants);
  if (view === 'side') return path('M-25,-16H23C25,-2 24,10 18,16C8,19 -10,19 -20,15C-26,8 -27,-2 -25,-16Z', L.pants);
  return path('M-40,-16H40C42,-2 40,10 34,16C24,20 12,18 6,14L0,8L-6,14C-12,18 -24,20 -34,16C-40,10 -42,-2 -40,-16Z', L.pants);
}

function skirtArt(L, view, lap) {
  if (L.legwear !== 'skirt') return '';
  const c = L.pants, sh = L.pantsShade;
  let s;
  if (lap) {
    s = path('M-46,-18H46L56,30C34,38 -34,38 -56,30Z', c);
    s += path('M-56,30C-34,38 34,38 56,30L55,25C34,32 -34,32 -55,25Z', sh, shade(0.6));
    for (const x of [-26, -8, 10, 28]) s += path(`M${x},-12L${x * 1.18},33`, 'none', strokeOnly(sh, 1.5));
    return s;
  }
  if (view === 'side') {
    s = path('M-27,-18H25L38,48C20,54 -24,54 -40,48Z', c);
    s += path('M-40,48C-24,54 20,54 38,48L37,42C20,48 -24,48 -39,42Z', sh, shade(0.6));
    for (const x of [-14, 4, 18]) s += path(`M${x},-12L${x * 1.3},50`, 'none', strokeOnly(sh, 1.5));
    return s;
  }
  s = path('M-45,-18H45L57,50C40,57 -40,57 -57,50Z', c);
  s += path('M-57,50C-40,57 40,57 57,50L56,44C40,50 -40,50 -56,44Z', sh, shade(0.6));
  for (const x of [-27, -9, 9, 27]) s += path(`M${x},-12L${x * 1.2},53`, 'none', strokeOnly(sh, 1.5));
  return s;
}

// ---------------------------------------------------------------------------
// Faces

function eyeFront(x, y, L, side) {
  let s = ellipse(x, y + 1, 9.6, 11.6, '#ffffff', NONE);
  s += ellipse(x + 0.5, y + 1.5, 7.8, 10.6, L.iris, { 'stroke-width': 1.3 });
  s += path(`M${x - 7.3},${y - 2}C${x - 5},${y - 8} ${x + 6},${y - 8} ${x + 8.3},${y - 2}Z`, INK, shade(0.35));
  s += ellipse(x + 0.5, y + 6, 5.6, 4.4, L.irisHi, shade(0.9));
  s += ellipse(x + 0.5, y + 1, 3.6, 5.4, '#2b2522', NONE);
  s += ellipse(x + 3.4, y - 3.2, 3.3, 3.9, '#ffffff', NONE);
  s += circle(x - 2.6, y + 6, 1.6, '#ffffff', NONE);
  s += path(`M${x - 11},${y - 3}C${x - 7},${y - 11} ${x + 6},${y - 12} ${x + 11},${y - 5}`, 'none', strokeOnly(INK, 3.6));
  s += path(`M${x + side * 10},${y - 6 + (side > 0 ? 1 : 3)}l${side * 4.5},-2.5`, 'none', strokeOnly(INK, 2.4));
  s += path(`M${x - 4.5},${y + 13}Q${x},${y + 14} ${x + 4.5},${y + 13}`, 'none', strokeOnly('#a06a5a', 1.2));
  return s;
}

function faceFront(L) {
  const ex = 19, ey = -172;
  let s = path(FACE, L.skin);
  s += path('M-45,-202C-30,-190 -12,-188 0,-190C12,-188 30,-190 45,-202L45,-210H-45Z', L.skinShade, shade(0.38));
  for (const x of [-27, 27]) {
    s += ellipse(x, -156, 7.5, 3.8, '#f49ab0', shade(0.55));
    for (const d of [-3, 0, 3]) s += line(x + d - 1.2, -154.5, x + d + 1.2, -157.5, '#e7798f', strokeOnly('#e7798f', 1));
  }
  s += path('M1,-163l-1.4,2.6', 'none', strokeOnly(L.skinShade, 1.5));
  s += `<g data-face="eyes-open">${eyeFront(-ex, ey, L, -1)}${eyeFront(ex, ey, L, 1)}</g>`;
  s += `<g data-face="eyes-closed" display="none">${[-ex, ex].map((x) => path(`M${x - 9},${ey}Q${x},${ey + 6} ${x + 9},${ey}`, 'none', strokeOnly(INK, 2.8))).join('')}</g>`;
  s += `<g data-face="eyes-happy" display="none">${[-ex, ex].map((x) => path(`M${x - 9},${ey + 3}Q${x},${ey - 7} ${x + 9},${ey + 3}`, 'none', strokeOnly(INK, 2.8))).join('')}</g>`;
  s += `<g data-face="mouth-smile">${path('M-4.5,-151.5Q0,-148 4.5,-151.5', 'none', strokeOnly(INK, 1.8))}</g>`;
  s += `<g data-face="mouth-open" display="none">${path('M-5,-153Q0,-152 5,-153Q4,-146 0,-145.5Q-4,-146 -5,-153Z', '#c4505a', { 'stroke-width': 1.5 })}${ellipse(0, -147.6, 2.6, 1.4, '#f08a8a', NONE)}</g>`;
  s += `<g data-face="mouth-o" display="none">${ellipse(0, -150, 2.8, 3.4, '#c4505a', { 'stroke-width': 1.4 })}</g>`;
  return s;
}

function faceSide(L) {
  let s = path(FACE_SIDE, L.skin);
  s += ellipse(33, -157, 6.5, 3.4, '#f49ab0', shade(0.55));
  for (const d of [-2.5, 0.5, 3.5]) s += line(33 + d - 1, -155.5, 33 + d + 1, -158.5, '#e7798f', strokeOnly('#e7798f', 1));
  const open = ellipse(36, -173, 5.8, 10.6, '#ffffff', NONE)
    + ellipse(37.2, -172, 4.5, 9.4, L.iris, { 'stroke-width': 1.2 })
    + ellipse(37.4, -168, 3.2, 4, L.irisHi, shade(0.9))
    + ellipse(37.6, -173, 2.2, 4.8, '#2b2522', NONE)
    + circle(38.8, -177, 2, '#ffffff', NONE)
    + path('M26,-182C30,-187 38,-187 43,-181', 'none', strokeOnly(INK, 3.4))
    + path('M27,-181l-5,-3', 'none', strokeOnly(INK, 2.4));
  s += `<g data-face="eyes-open">${open}</g>`;
  s += `<g data-face="eyes-closed" display="none">${path('M27,-173Q35,-168 43,-173', 'none', strokeOnly(INK, 2.8))}</g>`;
  s += `<g data-face="eyes-happy" display="none">${path('M27,-171Q35,-180 43,-171', 'none', strokeOnly(INK, 2.8))}</g>`;
  s += `<g data-face="mouth-smile">${path('M41,-152Q44.5,-149.5 47.5,-152.5', 'none', strokeOnly(INK, 1.8))}</g>`;
  s += `<g data-face="mouth-open" display="none">${path('M40,-153Q44,-152 47.5,-153.5Q46.5,-147 43,-146.5Q40.5,-148 40,-153Z', '#c4505a', { 'stroke-width': 1.4 })}</g>`;
  s += `<g data-face="mouth-o" display="none">${ellipse(44.5, -151, 2.4, 3, '#c4505a', { 'stroke-width': 1.3 })}</g>`;
  return s;
}

function snowflake(x, y, r, col, w = 1.3) {
  let s = '';
  for (let i = 0; i < 3; i++) {
    const a = (i * Math.PI) / 3 + Math.PI / 2;
    s += line(x - Math.cos(a) * r, y - Math.sin(a) * r, x + Math.cos(a) * r, y + Math.sin(a) * r, col, strokeOnly(col, w));
  }
  return s;
}

// ---------------------------------------------------------------------------
// Torsos and heads, by view and identity

function torsoFront(L) {
  let s = '';
  if (L.extra === 'glasses') {
    s += path(TORSO, L.sleeve);
    s += path('M-4,-122H4L6,-100L0,-92L-6,-100Z', '#8a5a3c', { 'stroke-width': 1.6 });
    s += path('M-36,-125C-38,-112 -44,-100 -45,-84C-46,-64 -44,-40 -45,-2H45C44,-40 46,-64 45,-84C44,-100 38,-112 36,-125L17,-125L0,-90L-17,-125Z', L.top);
    s += path('M-17,-125L0,-90L17,-125', 'none', strokeOnly(L.topHi, 3));
    s += path('M-45,-12H45V-2H-45Z', L.topShade, { 'stroke-width': 1.8 });
    for (let x = -40; x <= 40; x += 6) s += line(x, -11, x, -3, L.topHi, strokeOnly(L.topHi, 1.2));
    for (const cx of [-26, 26]) s += path(`M${cx},-84C${cx - 4},-76 ${cx + 4},-68 ${cx},-60C${cx - 4},-52 ${cx + 4},-44 ${cx},-36C${cx - 4},-28 ${cx + 4},-22 ${cx},-14`, 'none', { stroke: L.topShade, 'stroke-width': 1.6, opacity: 0.8 });
    s += path('M-45,-84C-46,-60 -44,-30 -45,-12L-37,-12C-39,-40 -39,-64 -37,-86Z', L.topShade, shade(0.5));
  } else if (L.extra === 'clip-pencil') {
    s += path(TORSO, L.collar);
    for (const y of [-112, -98, -84]) s += circle(0, y, 1.8, '#e8d9bd', { 'stroke-width': 1 });
    s += path('M-12,-128C-28,-127 -45,-124 -51,-113C-55,-104 -52,-80 -46,-56C-43,-40 -46,-18 -46,-2H-9C-11,-30 -13,-62 -15,-92C-16,-108 -15,-120 -12,-128Z', L.top);
    s += path('M12,-128C28,-127 45,-124 51,-113C55,-104 52,-80 46,-56C43,-40 46,-18 46,-2H9C11,-30 13,-62 15,-92C16,-108 15,-120 12,-128Z', L.top);
    s += path('M-46,-12H-9V-2H-46ZM46,-12H9V-2H46Z', L.topShade, { 'stroke-width': 1.8 });
    for (let x = -42; x <= 42; x += 6) if (Math.abs(x) > 11) s += line(x, -11, x, -3, L.topHi, strokeOnly(L.topHi, 1.1));
    for (const [x, y] of [[14, -84], [13, -62], [12, -40], [11, -20]]) s += circle(x, y, 2.6, '#fbf1dc', { 'stroke-width': 1.2 });
    s += path('M-40,-44h16v12a3,3 0 0 1 -3,3h-10a3,3 0 0 1 -3,-3z', L.topShade, { 'stroke-width': 1.4, opacity: 0.9 });
    for (let i = 0; i < 16; i++) s += circle(-40 + ((i * 23) % 80), -108 + ((i * 37) % 88), 1.1, L.topHi, NONE);
    s += path('M-46,-56C-43,-40 -46,-24 -46,-14L-36,-14C-38,-30 -38,-46 -40,-60Z', L.topShade, shade(0.5));
  } else {
    s += path(TORSO, L.top);
    s += line(0, -124, 0, -4, L.topShade, strokeOnly(L.topShade, 2));
    s += path(rr(-3.5, -118, 7, 10, 2), '#e8eef6', { 'stroke-width': 1.3 });
    s += path('M-46,-11H46V-2H-46Z', L.topShade, { 'stroke-width': 1.8 });
    s += path('M-38,-42L-20,-36M38,-42L20,-36', 'none', strokeOnly(L.topShade, 1.8));
    s += circle(26, -98, 7.5, '#ffffff', { 'stroke-width': 1.6 });
    s += snowflake(26, -98, 5, '#557fba', 1.4);
    s += path('M-46,-56C-43,-40 -46,-24 -46,-14L-36,-14C-38,-30 -38,-46 -40,-60Z', L.topShade, shade(0.5));
  }
  s += path('M-12,-128C-28,-127 -45,-124 -51,-113', 'none', { stroke: '#ffffff', 'stroke-width': 2.2, opacity: 0.35 });
  s += path('M12,-128C28,-127 45,-124 51,-113', 'none', { stroke: '#ffffff', 'stroke-width': 2.2, opacity: 0.35 });
  return s;
}

function torsoSide(L) {
  let s = '';
  if (L.extra === 'glasses') {
    s += path(SIDE_TORSO, L.sleeve);
    s += path('M18,-122L26,-110L24,-96L19,-102Z', '#8a5a3c', { 'stroke-width': 1.5 });
    s += path('M-2,-128C-14,-128 -23,-123 -25,-112C-28,-96 -27,-76 -25,-58C-24,-40 -26,-20 -26,-2H24C24,-20 21,-40 21,-56C22,-72 27,-90 26,-100L19,-104L12,-124Z', L.top);
    s += path('M-26,-12H24V-2H-26Z', L.topShade, { 'stroke-width': 1.8 });
    for (let x = -22; x <= 20; x += 6) s += line(x, -11, x, -3, L.topHi, strokeOnly(L.topHi, 1.2));
    s += path('M6,-84C2,-76 10,-68 6,-60C2,-52 10,-44 6,-36C2,-28 10,-22 6,-14', 'none', { stroke: L.topShade, 'stroke-width': 1.6, opacity: 0.8 });
  } else if (L.extra === 'clip-pencil') {
    s += path(SIDE_TORSO, L.collar);
    s += path('M-4,-130C-16,-130 -25,-125 -27,-114C-30,-98 -28,-78 -26,-58C-25,-40 -27,-20 -27,-2H19C19,-30 17,-60 17,-80C17,-100 19,-118 13,-128Z', L.top);
    s += path('M-27,-12H19V-2H-27Z', L.topShade, { 'stroke-width': 1.8 });
    for (const y of [-96, -74, -52, -30]) s += circle(18, y, 2.4, '#fbf1dc', { 'stroke-width': 1.1 });
    for (let i = 0; i < 10; i++) s += circle(-22 + ((i * 17) % 38), -108 + ((i * 37) % 88), 1.1, L.topHi, NONE);
  } else {
    s += path(SIDE_TORSO, L.top);
    s += path('M27,-110C23,-90 22,-60 23,-4', 'none', strokeOnly(L.topShade, 1.8));
    s += path('M-27,-11H25V-2H-27Z', L.topShade, { 'stroke-width': 1.8 });
    s += circle(16, -100, 6.5, '#ffffff', { 'stroke-width': 1.5 });
    s += snowflake(16, -100, 4.3, '#557fba', 1.3);
  }
  s += path('M-27,-110C-30,-90 -27,-60 -26,-30', 'none', { stroke: L.topShade, 'stroke-width': 5, opacity: 0.35 });
  s += path('M-4,-130C-16,-130 -25,-125 -27,-114', 'none', { stroke: '#ffffff', 'stroke-width': 2.2, opacity: 0.35 });
  return s;
}

function neckFront(L) {
  let s = path('M-11,-150V-124C-6,-120 6,-120 11,-124V-150Z', L.skin);
  s += path('M-11,-146C-4,-138 4,-138 11,-146V-150H-11Z', L.skinShade, shade(0.7));
  if (L.extra === 'glasses') {
    s += path('M-15,-130L-1,-113L-4,-127ZM15,-130L1,-113L4,-127Z', L.collar, { 'stroke-width': 1.6 });
  } else if (L.extra === 'clip-pencil') {
    s += path('M-19,-127C-17,-136 -4,-138 0,-131C4,-138 17,-136 19,-127C13,-121 4,-122 0,-127C-4,-122 -13,-121 -19,-127Z', L.collar, { 'stroke-width': 1.8 });
  } else {
    s += path('M-17,-124V-138C-8,-142 8,-142 17,-138V-124C8,-128 -8,-128 -17,-124Z', L.collar, { 'stroke-width': 1.8 });
  }
  return s;
}

function neckSide(L) {
  let s = path('M-6,-150V-124C0,-120 10,-120 14,-124V-150Z', L.skin);
  s += path('M-6,-146C2,-140 8,-140 14,-144V-150H-6Z', L.skinShade, shade(0.7));
  if (L.extra === 'glasses') s += path('M2,-133L19,-131L21,-122L8,-125Z', L.collar, { 'stroke-width': 1.6 });
  else if (L.extra === 'clip-pencil') s += path('M-2,-132C6,-135 16,-133 22,-126C14,-121 6,-123 -2,-126Z', L.collar, { 'stroke-width': 1.7 });
  else s += path('M-10,-124V-138C0,-142 12,-142 18,-138V-124C8,-128 -2,-128 -10,-124Z', L.collar, { 'stroke-width': 1.8 });
  return s;
}

function earFront(L, x) {
  return ellipse(x, -175, 7, 11, L.skin, { 'stroke-width': 2 }) + path(`M${x},-181q${x < 0 ? -3 : 3},5 0,11`, 'none', strokeOnly(L.skinShade, 1.4));
}

/** Front head: { head, hairBack, rim }. */
function headFront(L) {
  let back = '';
  let s = neckFront(L);
  let hair = '';
  let rim = 'M-54,-186C-58,-224 -30,-252 0,-252C30,-252 58,-224 54,-186';
  if (L.hairStyle === 'short') {
    s += earFront(L, -48) + earFront(L, 48) + faceFront(L);
    hair += path('M-50,-180C-56,-222 -30,-252 2,-252C34,-252 56,-222 50,-180L46,-184C45,-196 41,-204 35,-210C29,-200 19,-194 7,-191C13,-197 15,-203 14,-208C3,-198 -11,-192 -26,-190C-20,-196 -18,-202 -18,-207C-27,-199 -36,-193 -45,-186Z', L.hair);
    hair += path('M30,-226C40,-218 46,-206 48,-190L46,-184C45,-196 41,-204 35,-210Z', L.hairShade, shade(0.55));
    for (const d of ['M2,-250C-8,-236 -16,-212 -26,-190', 'M2,-250C8,-232 11,-216 14,-208', 'M2,-250C20,-240 30,-226 35,-210', 'M2,-250C-20,-242 -36,-222 -45,-186']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-28,-234C-14,-243 14,-243 28,-234C20,-236 12,-230 4,-236C-4,-230 -16,-238 -28,-234Z', L.hairHi, shade(0.9));
    // Round glasses.
    for (const x of [-19, 19]) {
      hair += circle(x, -172, 13, 'rgba(225,238,255,0.22)', strokeOnly('#3a2c24', 2.3));
      hair += path(`M${x + 3},-182A10,10 0 0 1 ${x + 10},-174`, 'none', { stroke: '#ffffff', 'stroke-width': 1.6, opacity: 0.85 });
    }
    hair += path('M-6,-174Q0,-178 6,-174M-32,-175L-47,-178M32,-175L47,-178', 'none', strokeOnly('#3a2c24', 2.2));
  } else if (L.hairStyle === 'bob') {
    back = path('M-56,-188C-58,-226 -30,-250 0,-250C30,-250 58,-226 56,-188C57,-166 57,-150 53,-134C46,-129 38,-131 32,-135H-32C-38,-131 -46,-129 -53,-134C-57,-150 -57,-166 -56,-188Z', L.hairShade);
    s += faceFront(L) + earFront(L, 48);
    hair += path('M-57,-188C-59,-227 -30,-251 0,-251C30,-251 59,-227 57,-188C57,-182 53,-180 47,-185C45,-196 41,-202 36,-204C33,-196 28,-191 22,-193C20,-188 14,-186 9,-190C5,-185 -2,-185 -5,-190C-10,-186 -17,-187 -19,-192C-24,-188 -31,-190 -33,-195C-37,-185 -40,-170 -40,-150C-40,-142 -42,-136 -46,-133C-51,-131 -55,-132 -57,-136C-59,-152 -58,-170 -57,-188Z', L.hair);
    for (const d of ['M-2,-248C-14,-236 -26,-216 -33,-195', 'M-2,-248C-2,-230 -4,-206 -5,-190', 'M-2,-248C10,-234 18,-212 22,-193', 'M-46,-200C-50,-180 -50,-156 -48,-136']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-32,-232C-18,-243 18,-243 32,-232C22,-235 14,-228 4,-235C-6,-228 -20,-237 -32,-232Z', L.hairHi, shade(0.9));
    // Pencil behind the ear, the yellow clip in the fringe.
    hair += path('M36,-200L64,-180L61,-176L33,-196Z', '#f5c542', { 'stroke-width': 1.6 });
    hair += path('M61,-182L68,-177L65,-173L59,-178Z', '#f49ab0', { 'stroke-width': 1.4 });
    hair += path('M33,-196L36,-200L30,-200Z', '#e8c9a0', { 'stroke-width': 1.2 });
    hair += path('M-40,-212L-20,-218L-18,-212L-38,-206Z', '#f5c542', { 'stroke-width': 1.6 });
    hair += circle(-29, -212, 2.4, '#fff3b0', NONE);
  } else {
    back = path('M-58,-196C-60,-230 -30,-254 0,-254C30,-254 60,-230 58,-196C60,-150 66,-100 64,-56L54,-66L46,-50L36,-64L24,-52L12,-62L0,-50L-12,-62L-24,-52L-36,-64L-46,-50L-54,-66L-64,-56C-66,-100 -60,-150 -58,-196Z', L.hair);
    back += path('M-62,-90C-40,-98 -20,-92 0,-96C20,-92 40,-98 62,-90L64,-56L54,-66L46,-50L36,-64L24,-52L12,-62L0,-50L-12,-62L-24,-52L-36,-64L-46,-50L-54,-66L-64,-56Z', L.hairShade, shade(0.75));
    s += faceFront(L);
    hair += path('M-56,-190C-58,-228 -30,-252 0,-252C30,-252 58,-228 56,-190C58,-160 56,-130 52,-100L46,-90L43,-104C41,-130 41,-160 39,-182L34,-189L30,-178L24,-191L16,-182L10,-195L2,-181L-4,-195L-12,-182L-18,-193L-26,-179L-30,-190L-38,-182C-41,-160 -41,-130 -43,-104L-46,-90L-52,-100C-56,-130 -58,-160 -56,-190Z', L.hair);
    for (const d of ['M0,-250C-14,-234 -22,-212 -26,-190', 'M0,-250C2,-232 2,-210 2,-190', 'M0,-250C14,-234 20,-212 24,-190', 'M-48,-196C-50,-160 -50,-130 -48,-104', 'M48,-196C50,-160 50,-130 48,-104']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-34,-230C-20,-242 20,-242 34,-230C24,-234 16,-226 6,-233C-4,-226 -20,-235 -34,-230Z', L.hairHi, { stroke: '#c9d3ea', 'stroke-width': 1 });
    // Headset: band, ear cups (a snowflake on one), the mic boom.
    hair += path('M-55,-176C-62,-222 -32,-258 0,-258C32,-258 62,-222 55,-176', 'none', strokeOnly(INK, 6.5));
    hair += path('M-55,-176C-62,-222 -32,-258 0,-258C32,-258 62,-222 55,-176', 'none', strokeOnly('#3b4556', 3.6));
    for (const x of [-54, 54]) {
      hair += path(rr(x - 8, -188, 16, 26, 5), '#7fb8e0', { 'stroke-width': 2 });
      hair += path(rr(x - 4, -184, 8, 18, 3), '#557fba', NONE);
    }
    hair += snowflake(54, -175, 3.6, '#ffffff', 1.2);
    hair += path('M-52,-164C-48,-150 -36,-144 -21,-146', 'none', strokeOnly(INK, 3.6));
    hair += path('M-52,-164C-48,-150 -36,-144 -21,-146', 'none', strokeOnly('#3b4556', 1.6));
    hair += circle(-19, -146, 3.2, '#3b4556', { 'stroke-width': 1.4 });
    rim = 'M-58,-196C-60,-230 -30,-258 0,-258C30,-258 60,-230 58,-196';
  }
  return { head: s + hair, hairBack: back, rim };
}

/** Side head, facing right: { head, hairBack, rim }. */
function headSide(L, view) {
  let back = '';
  let s = neckSide(L);
  let hair = '';
  const ear = ellipse(-2, -175, 7.5, 11.5, L.skin, { 'stroke-width': 2 }) + path('M-4,-181q-3,6 1,12', 'none', strokeOnly(L.skinShade, 1.4));
  let rim = 'M-48,-190C-50,-222 -26,-252 6,-252C32,-252 48,-232 50,-206';
  s += faceSide(L);
  if (L.hairStyle === 'short') {
    s += ear;
    hair += path('M50,-204C52,-232 34,-252 6,-252C-26,-254 -50,-224 -47,-188C-46,-174 -46,-162 -43,-153C-34,-152 -22,-156 -14,-162C-10,-170 -10,-182 -6,-188C0,-190 6,-190 9,-188C9,-180 9,-172 7,-166L12,-166C14,-174 16,-184 16,-192C22,-194 28,-198 30,-202C34,-198 38,-198 42,-200C46,-200 48,-202 50,-204Z', L.hair);
    hair += path('M-46,-184C-44,-170 -42,-160 -40,-154C-30,-154 -20,-158 -14,-164C-14,-172 -16,-180 -20,-186Z', L.hairShade, shade(0.5));
    for (const d of ['M10,-248C-10,-240 -30,-220 -40,-190', 'M10,-248C0,-232 -6,-212 -6,-190', 'M10,-248C24,-236 30,-218 30,-202']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-20,-238C-6,-248 18,-248 30,-238C20,-240 12,-234 4,-240C-4,-234 -12,-242 -20,-238Z', L.hairHi, shade(0.9));
    hair += ellipse(39, -173, 4.6, 12, 'rgba(225,238,255,0.22)', strokeOnly('#3a2c24', 2.3));
    hair += path('M34,-178L-2,-182', 'none', strokeOnly('#3a2c24', 2.2));
  } else if (L.hairStyle === 'bob') {
    hair += path('M50,-204C52,-232 34,-253 4,-253C-30,-253 -56,-226 -54,-186C-54,-164 -54,-148 -50,-136C-42,-132 -30,-133 -22,-136C-16,-138 -12,-142 -10,-148C-12,-160 -12,-176 -8,-188C-2,-192 6,-192 12,-190C16,-192 22,-196 26,-201C30,-196 34,-195 38,-198C42,-196 46,-198 50,-204Z', L.hair);
    hair += path('M-54,-170C-54,-158 -53,-146 -50,-136C-42,-132 -30,-133 -22,-136L-20,-150C-30,-150 -44,-156 -54,-170Z', L.hairShade, shade(0.6));
    for (const d of ['M6,-250C-14,-244 -34,-226 -44,-196', 'M6,-250C-8,-232 -16,-206 -20,-176', 'M6,-250C18,-236 24,-216 26,-201']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-26,-238C-10,-249 16,-249 30,-238C20,-240 12,-234 4,-240C-6,-234 -14,-242 -26,-238Z', L.hairHi, shade(0.9));
    hair += ear;
    // Facing right shows her right side (the clip); facing left, her left side
    // (the pencil behind the ear). Never both, never on the wrong side.
    if (view === 'left') {
      hair += path('M-22,-196L8,-182L6,-178L-24,-192Z', '#f5c542', { 'stroke-width': 1.6 });
      hair += path('M-24,-192L-22,-196L-29,-197Z', '#e8c9a0', { 'stroke-width': 1.2 });
      hair += path('M6,-182L12,-179L10,-175L4,-178Z', '#f49ab0', { 'stroke-width': 1.2 });
    } else {
      hair += path('M4,-216L24,-208L22,-202L2,-210Z', '#f5c542', { 'stroke-width': 1.6 });
      hair += circle(12, -210, 2, '#fff3b0', NONE);
    }
  } else {
    back = path('M-30,-236C-56,-214 -60,-170 -58,-130C-58,-104 -55,-80 -52,-58L-44,-70L-38,-54L-30,-68L-22,-56L-14,-66C-16,-96 -14,-124 -10,-150Z', L.hair);
    back += path('M-58,-100C-48,-104 -30,-100 -15,-104L-14,-66L-22,-56L-30,-68L-38,-54L-44,-70L-52,-58C-55,-74 -57,-88 -58,-100Z', L.hairShade, shade(0.75));
    hair += path('M50,-204C52,-232 34,-254 4,-254C-30,-254 -56,-226 -54,-186C-54,-170 -50,-156 -42,-146C-30,-150 -18,-160 -10,-170C-10,-180 -8,-186 -4,-190C2,-192 8,-192 12,-190C18,-194 24,-198 28,-203C32,-197 38,-196 42,-200C46,-199 48,-201 50,-204Z', L.hair);
    hair += path('M10,-192C16,-170 18,-140 14,-106L8,-114L2,-102C4,-130 2,-164 2,-188Z', L.hair);
    for (const d of ['M6,-250C-14,-244 -34,-226 -44,-196', 'M6,-250C-6,-232 -10,-206 -10,-180', 'M8,-188C12,-164 12,-136 9,-112']) hair += path(d, 'none', strokeOnly(L.hairShade, 1.4));
    hair += path('M-26,-238C-10,-250 16,-250 30,-238C20,-241 12,-234 4,-241C-6,-234 -14,-243 -26,-238Z', L.hairHi, { stroke: '#c9d3ea', 'stroke-width': 1 });
    hair += path('M-4,-188C-8,-224 -2,-252 8,-258', 'none', strokeOnly(INK, 6.5));
    hair += path('M-4,-188C-8,-224 -2,-252 8,-258', 'none', strokeOnly('#3b4556', 3.6));
    hair += path(rr(-13, -190, 22, 28, 7), '#7fb8e0', { 'stroke-width': 2 });
    hair += path(rr(-8, -185, 12, 18, 4), '#557fba', NONE);
    hair += snowflake(-2, -176, 4, '#ffffff', 1.2);
    hair += path('M6,-166C18,-156 30,-150 40,-150', 'none', strokeOnly(INK, 3.6));
    hair += path('M6,-166C18,-156 30,-150 40,-150', 'none', strokeOnly('#3b4556', 1.6));
    hair += circle(41, -150, 3.2, '#3b4556', { 'stroke-width': 1.4 });
    rim = 'M-48,-190C-50,-222 -26,-254 6,-254C32,-254 48,-232 50,-206';
  }
  return { head: s + hair, hairBack: back, rim };
}

// ---------------------------------------------------------------------------
// Builders. Each returns { parts, rims, piv, order }, every RIG part present.

const ORDER = {
  front: ['hairBack', 'thighL', 'footL', 'shinL', 'thighR', 'footR', 'shinR', 'legs', 'skirt', 'torso', 'head', 'armL_upper', 'armL_lower', 'armR_upper', 'armR_lower', 'item'],
  frontSeat: ['hairBack', 'shinL', 'footL', 'shinR', 'footR', 'legs', 'thighL', 'thighR', 'skirt', 'torso', 'head', 'armL_upper', 'armL_lower', 'armR_upper', 'armR_lower', 'item'],
  back: ['thighL', 'footL', 'shinL', 'thighR', 'footR', 'shinR', 'legs', 'skirt', 'armL_lower', 'armR_lower', 'item', 'torso', 'hairBack', 'armL_upper', 'armR_upper', 'head'],
  side: ['armL_upper', 'armL_lower', 'thighL', 'footL', 'shinL', 'hairBack', 'thighR', 'footR', 'shinR', 'legs', 'skirt', 'torso', 'head', 'armR_upper', 'armR_lower', 'item'],
};

function shoulderRims(P) {
  const r = {};
  for (const [k, sd] of [['L', -1], ['R', 1]]) {
    const S = P[`shoulder${k}`], E = P[`elbow${k}`];
    r[`arm${k}_upper`] = `<path d="M${S[0] + sd * 12},${S[1] + 2}L${E[0] + sd * 10},${E[1] - 2}"/>`;
  }
  return r;
}

export function frontView(L, stance) {
  const lap = stance === 'sit';
  const P = lap ? FB_SEAT : FB;
  const parts = {};
  for (const [k, sd] of [['L', -1], ['R', 1]]) {
    const a = armArt(L, P, k, sd, false);
    parts[`arm${k}_upper`] = a.up;
    parts[`arm${k}_lower`] = a.lo;
    const g = legArt(L, P, k, 'front', { lap });
    parts[`thigh${k}`] = g.thigh; parts[`shin${k}`] = g.shin; parts[`foot${k}`] = g.foot;
  }
  parts.legs = pelvisArt(L, 'front', lap);
  parts.skirt = skirtArt(L, 'front', lap);
  parts.torso = torsoFront(L);
  const h = headFront(L);
  parts.head = h.head;
  parts.hairBack = h.hairBack;
  parts.item = '';
  const rims = { head: `<path d="${h.rim}"/>`, torso: '<path d="M-51,-113C-45,-124 -28,-127 -12,-128M12,-128C28,-127 45,-124 51,-113"/>', ...shoulderRims(P) };
  return { parts, rims, piv: P, order: lap ? ORDER.frontSeat : ORDER.front };
}

export function sideView(L, view) {
  const P = SIDE;
  const parts = {};
  for (const k of ['L', 'R']) {
    const far = k === 'L';
    const a = armArt(L, P, k, -1, far);
    parts[`arm${k}_upper`] = a.up;
    parts[`arm${k}_lower`] = a.lo;
    const g = legArt(L, P, k, 'side', { far });
    parts[`thigh${k}`] = g.thigh; parts[`shin${k}`] = g.shin; parts[`foot${k}`] = g.foot;
  }
  parts.legs = pelvisArt(L, 'side', false);
  parts.skirt = skirtArt(L, 'side', false);
  parts.torso = torsoSide(L);
  const h = headSide(L, view);
  parts.head = h.head;
  parts.hairBack = h.hairBack;
  parts.item = '';
  const rims = {
    head: `<path d="${h.rim}"/>`,
    torso: '<path d="M-4,-130C-16,-130 -25,-125 -27,-114C-30,-98 -28,-78 -26,-58"/>',
    armR_upper: '<path d="M-10,-104L-11,-58"/>',
  };
  return { parts, rims, piv: P, order: ORDER.side };
}

/** Standing back view: the style frame's torso and head over standing limbs. */
export function backStandView(L, seated) {
  const P = FB;
  const parts = { torso: seated.parts.torso, head: seated.parts.head, hairBack: '', item: '' };
  for (const [k, sd] of [['L', -1], ['R', 1]]) {
    const a = armArt(L, P, k, sd, false);
    parts[`arm${k}_upper`] = a.up;
    parts[`arm${k}_lower`] = a.lo;
    const g = legArt(L, P, k, 'back');
    parts[`thigh${k}`] = g.thigh; parts[`shin${k}`] = g.shin; parts[`foot${k}`] = g.foot;
  }
  parts.legs = pelvisArt(L, 'back', false);
  parts.skirt = skirtArt(L, 'back', false);
  const rims = { head: seated.rims.head, torso: seated.rims.torso, ...shoulderRims(P) };
  return { parts, rims, piv: P, order: ORDER.back };
}

export const BACK_SEAT_ORDER = ['legs', 'thighL', 'footL', 'shinL', 'thighR', 'footR', 'shinR', 'skirt', 'armL_lower', 'armR_lower', 'item', 'torso', 'hairBack', 'armL_upper', 'armR_upper', 'head'];

// ---------------------------------------------------------------------------
// Held items, drawn upright around the hand centre H = [hx, hy].

export const ITEMS = ['none', 'mug', 'can', 'book', 'papers', 'snack'];

export function itemArt(item, mode, L, H, view = 'back') {
  const [x, y] = H;
  let s = '';
  if (item === 'mug') {
    s += path(`M${x + 3},${y - 6}C${x - 4},${y - 6} ${x - 4},${y + 5} ${x + 3},${y + 5}`, 'none', strokeOnly(INK, 5));
    s += path(`M${x + 3},${y - 6}C${x - 4},${y - 6} ${x - 4},${y + 5} ${x + 3},${y + 5}`, 'none', strokeOnly(L.mug, 2.4));
    s += path(rr(x + 3, y - 11, 18, 21, 4), L.mug, { 'stroke-width': 1.8 });
    s += path(`M${x + 3},${y - 2}h18v5h-18z`, L.mugBand, NONE);
    s += ellipse(x + 12, y - 11, 9, 2.4, '#8a5a3c', { 'stroke-width': 1.4 });
    s += path(`M${x + 17},${y - 7}v12`, 'none', { stroke: '#ffffff', 'stroke-width': 2, opacity: 0.6 });
    s += `<g class="steam">${path(`M${x + 9},${y - 16}c-4,-5 4,-8 0,-14`, 'none', { stroke: '#ffffff', 'stroke-width': 2.4, opacity: 0.8 })}${path(`M${x + 15},${y - 16}c-4,-5 4,-8 0,-14`, 'none', { stroke: '#ffffff', 'stroke-width': 2.4, opacity: 0.8 })}</g>`;
  } else if (item === 'can') {
    s += path(`M${x + 26},${y + 16}Q${x + 40},${y + 12} ${x + 50},${y - 2}`, 'none', strokeOnly(INK, 7));
    s += path(`M${x + 26},${y + 16}Q${x + 40},${y + 12} ${x + 50},${y - 2}`, 'none', strokeOnly('#9ed8c6', 3.6));
    s += ellipse(x + 52, y - 4, 4.5, 6.5, '#7fc4ae', { 'stroke-width': 1.6, transform: `rotate(40 ${x + 52} ${y - 4})` });
    s += path(rr(x - 8, y + 4, 38, 28, 9), '#9ed8c6', { 'stroke-width': 2.2 });
    s += path(`M${x - 6},${y + 22}h34v6a6,6 0 0 1 -6,4h-22a6,6 0 0 1 -6,-4z`, '#6fb3a0', shade(0.7));
    s += path(`M${x - 4},${y + 6}C${x - 4},${y - 8} ${x + 22},${y - 8} ${x + 22},${y + 6}`, 'none', strokeOnly(INK, 6));
    s += path(`M${x - 4},${y + 6}C${x - 4},${y - 8} ${x + 22},${y - 8} ${x + 22},${y + 6}`, 'none', strokeOnly('#9ed8c6', 3));
    s += path(`M${x},${y + 10}h8`, 'none', { stroke: '#ffffff', 'stroke-width': 2.4, opacity: 0.7 });
    s += `<g data-drops display="none">${[0, 1, 2].map(() => path('M0,-4C2,-1 3,1 3,2.5A3,3 0 0 1 -3,2.5C-3,1 -2,-1 0,-4Z', '#7cc6f0', { 'stroke-width': 1.1 })).join('')}</g>`;
  } else if (item === 'book') {
    if (mode === 'read' && view === 'front') {
      // Read facing us: the pages face the reader, so we see the outside of
      // the open book. Two covers meet at the spine, the page block's top
      // edge peeks over them (the camera is a little above), and the front
      // cover (on our right) carries a label.
      const cx = x - 26, cy = y - 8;
      s += path(`M${cx - 31},${cy - 16}C${cx - 22},${cy - 22} ${cx - 10},${cy - 23} ${cx},${cy - 20}C${cx + 10},${cy - 23} ${cx + 22},${cy - 22} ${cx + 31},${cy - 16}Z`, '#fffaf0', { 'stroke-width': 1.5 });
      s += path(`M${cx - 3},${cy - 19}L${cx - 34},${cy - 15}V${cy + 21}L${cx - 3},${cy + 21}Z`, L.book, { 'stroke-width': 2 });
      s += path(`M${cx + 3},${cy - 19}L${cx + 34},${cy - 15}V${cy + 21}L${cx + 3},${cy + 21}Z`, L.book, { 'stroke-width': 2 });
      s += path(`M${cx - 34},${cy + 9}V${cy + 21}L${cx - 3},${cy + 21}V${cy + 8}Z`, INK, shade(0.14));
      s += path(rr(cx - 4.5, cy - 20, 9, 42, 2.5), L.book, { 'stroke-width': 1.8 });
      s += path(rr(cx - 4.5, cy - 20, 9, 42, 2.5), INK, shade(0.22));
      s += path(`M${cx - 4},${cy - 12}h8M${cx - 4},${cy + 14}h8`, 'none', strokeOnly('#fffaf0', 1.4));
      s += path(rr(cx + 11, cy - 7, 16, 9, 1.5), '#fffaf0', { 'stroke-width': 1.2 });
      s += path(`M${cx + 14},${cy - 2.5}h10`, 'none', strokeOnly('#c9bfb2', 1.3));
      s += path(`M${cx + 30},${cy - 13}V${cy + 18}`, 'none', { stroke: '#ffffff', 'stroke-width': 2, opacity: 0.35 });
    } else if (mode === 'read') {
      const cx = x - 26, cy = y - 8;
      s += path(`M${cx - 34},${cy - 20}H${cx + 34}V${cy + 22}H${cx - 34}Z`, L.book, { 'stroke-width': 2 });
      s += path(`M${cx},${cy - 16}C${cx - 10},${cy - 20} ${cx - 22},${cy - 20} ${cx - 31},${cy - 17}V${cy + 18}C${cx - 22},${cy + 15} ${cx - 10},${cy + 15} ${cx},${cy + 19}Z`, '#fffaf0', { 'stroke-width': 1.5 });
      s += path(`M${cx},${cy - 16}C${cx + 10},${cy - 20} ${cx + 22},${cy - 20} ${cx + 31},${cy - 17}V${cy + 18}C${cx + 22},${cy + 15} ${cx + 10},${cy + 15} ${cx},${cy + 19}Z`, '#fffaf0', { 'stroke-width': 1.5 });
      for (let i = 0; i < 4; i++) s += path(`M${cx - 26},${cy - 9 + i * 7}h20M${cx + 6},${cy - 9 + i * 7}h20`, 'none', strokeOnly('#c9bfb2', 1.4));
    } else {
      s += path(rr(x - 3, y - 15, 25, 32, 3), L.book, { 'stroke-width': 1.8 });
      s += path(`M${x + 20},${y - 13}v28`, 'none', strokeOnly('#fffaf0', 2.4));
      s += path(rr(x + 2, y - 9, 13, 7, 1.5), '#fffaf0', { 'stroke-width': 1 });
    }
  } else if (item === 'papers') {
    s += path(rr(x - 2, y - 20, 26, 33, 2), '#f4ede0', { 'stroke-width': 1.5, transform: `rotate(-8 ${x + 11} ${y - 4})` });
    s += path(rr(x, y - 18, 26, 33, 2), '#fffdf7', { 'stroke-width': 1.5, transform: `rotate(5 ${x + 13} ${y - 2})` });
    for (let i = 0; i < 4; i++) s += path(`M${x + 5},${y - 10 + i * 6}h${i === 3 ? 9 : 15}`, 'none', strokeOnly('#9fb2cf', 1.4));
  } else if (item === 'snack') {
    s += path(`M${x + 10},${y - 14}C${x + 14},${y - 14} ${x + 24},${y + 2} ${x + 22},${y + 6}C${x + 20},${y + 9} ${x},${y + 9} ${x - 2},${y + 6}C${x - 4},${y + 2} ${x + 6},${y - 14} ${x + 10},${y - 14}Z`, '#fffdf7', { 'stroke-width': 1.6 });
    s += path(rr(x + 4, y + 1, 12, 8, 1.5), '#2f3a36', { 'stroke-width': 1.2 });
    s += circle(x + 13, y - 6, 1, '#c9bfb2', NONE);
  }
  return s;
}

// ---------------------------------------------------------------------------
// Emote bubbles: tail tip at (0, 0), the bubble above and to the right.

export const EMOTES = ['order', 'done', 'zzz', 'talk', 'heart', 'idea', 'music', 'coffee'];

export function emoteArt(kind) {
  const cx = 26, cy = -36;
  let s = path('M6,-17L0,0L19,-14Z', '#fffdf7', { 'stroke-width': 2.2 });
  s += path(rr(-6, -60, 64, 48, 18), '#fffdf7', { 'stroke-width': 2.4 });
  s += path('M7,-15L17,-14', 'none', strokeOnly('#fffdf7', 3));
  s += path('M2,-50C6,-56 14,-57 20,-57', 'none', { stroke: '#e6dfd2', 'stroke-width': 2.4 });
  let i = '';
  if (kind === 'order') {
    i += path(rr(cx - 15, cy - 10, 30, 21, 3), '#fff3d6', { 'stroke-width': 1.8 });
    i += path(`M${cx - 15},${cy - 9}L${cx},${cy + 3}L${cx + 15},${cy - 9}`, 'none', strokeOnly(INK, 1.8));
    i += circle(cx, cy + 2, 3.4, '#f08a6c', { 'stroke-width': 1.2 });
  } else if (kind === 'done') {
    i += circle(cx, cy, 13, '#8fcf6b', { 'stroke-width': 1.8 });
    i += path(`M${cx - 6},${cy}L${cx - 1.5},${cy + 5}L${cx + 7},${cy - 5}`, 'none', { stroke: '#ffffff', 'stroke-width': 3.8 });
  } else if (kind === 'zzz') {
    const z = (x, y, k) => path(`M${x},${y}h${k}l${-k},${k}h${k}`, 'none', strokeOnly('#6f8fd0', 2.8));
    i += z(cx - 15, cy - 2, 11) + z(cx + 1, cy - 9, 8) + z(cx + 11, cy - 15, 5);
  } else if (kind === 'talk') {
    for (const d of [-11, 0, 11]) i += circle(cx + d, cy, 3.8, '#8a7a72', NONE);
  } else if (kind === 'heart') {
    i += path(`M${cx},${cy + 11}C${cx - 14},${cy + 1} ${cx - 15},${cy - 10} ${cx - 7},${cy - 11}C${cx - 3},${cy - 11.5} ${cx - 1},${cy - 9} ${cx},${cy - 6}C${cx + 1},${cy - 9} ${cx + 3},${cy - 11.5} ${cx + 7},${cy - 11}C${cx + 15},${cy - 10} ${cx + 14},${cy + 1} ${cx},${cy + 11}Z`, '#f0607a', { 'stroke-width': 1.8 });
    i += ellipse(cx - 6, cy - 5, 2.6, 1.8, '#ffffff', { stroke: 'none', opacity: 0.8 });
  } else if (kind === 'idea') {
    for (const [a, b, c2, d] of [[-14, -14, -10, -10], [0, -20, 0, -16], [14, -14, 10, -10]]) i += line(cx + a, cy + b, cx + c2, cy + d, '#f2b33d', strokeOnly('#f2b33d', 2.2));
    i += circle(cx, cy - 1, 8.5, '#ffd96a', { 'stroke-width': 1.8 });
    i += path(rr(cx - 5, cy + 7, 10, 7, 2), '#b9bfcc', { 'stroke-width': 1.5 });
    i += path(`M${cx - 3},${cy + 4}L${cx - 1.5},${cy - 2}H${cx + 1.5}L${cx + 3},${cy + 4}`, 'none', strokeOnly('#c98a2a', 1.3));
  } else if (kind === 'music') {
    i += path(`M${cx - 4},${cy + 7}V${cy - 10}L${cx + 11},${cy - 13}V${cy + 4}`, 'none', strokeOnly(INK, 2));
    i += path(`M${cx - 4},${cy - 10}L${cx + 11},${cy - 13}V${cy - 8}L${cx - 4},${cy - 5}Z`, '#8f6fd6', { 'stroke-width': 1.4 });
    i += ellipse(cx - 8, cy + 8, 5, 3.6, '#8f6fd6', { 'stroke-width': 1.6 });
    i += ellipse(cx + 7, cy + 5, 5, 3.6, '#8f6fd6', { 'stroke-width': 1.6 });
  } else if (kind === 'coffee') {
    i += path(`M${cx - 4},${cy - 9}c-3,-4 3,-6 0,-10M${cx + 3},${cy - 9}c-3,-4 3,-6 0,-10`, 'none', strokeOnly('#c9b8a8', 1.8));
    i += ellipse(cx, cy + 9, 14, 3.2, '#f4ede0', { 'stroke-width': 1.6 });
    i += path(`M${cx + 8},${cy - 2}C${cx + 15},${cy - 2} ${cx + 15},${cy + 5} ${cx + 7},${cy + 5}`, 'none', strokeOnly(INK, 2));
    i += path(`M${cx - 10},${cy - 5}H${cx + 10}L${cx + 8},${cy + 6}C${cx + 6},${cy + 9} ${cx - 6},${cy + 9} ${cx - 8},${cy + 6}Z`, '#f08a6c', { 'stroke-width': 1.8 });
    i += ellipse(cx, cy - 5, 10, 2.2, '#8a5a3c', { 'stroke-width': 1.3 });
  }
  return `<g stroke="${INK}" stroke-linejoin="round" stroke-linecap="round">${s}${i}</g>`;
}
