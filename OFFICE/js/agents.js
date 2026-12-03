// agents.js — the characters: identity, views, the rig and the Agent API.
//
// Each character is a stack of flat SVG part groups (flat so the draw order
// can put a forearm behind the torso and an upper arm in front of it) on a
// small forward-kinematics rig (agent-motion.js `RIG`). Local units are 270
// per metre at scale 1, the furniture's scale, so line weights match.
//
// Views: 'back' (facing the glass), 'front' (facing us), 'right' and 'left'
// (one side view facing screen-right, mirrored for 'left'). The seated back
// view below is the style frame's art, kept exactly as approved; the other
// views are drawn in agent-art.js; actions, the walk and the IK are in
// agent-motion.js. The API behavior.js uses is in OFFICE/PLAN.md.
//
// Night: each character has two stacked SVGs with identical rigs — the body
// (tinted with the room) and a rim of monitor light along its edges (not
// tinted, faded in with the palette's `rim`). A third, untinted SVG holds
// the emote bubble.

import { DESK, DESK_SLOTS, project } from './world.js';
import { INK, n, g, path, ellipse, circle, line, attrs, ink } from './util.js';
import { ROSTER, AGENT_IDS } from './roster.js';
import { capsule, TORSO, frontView, sideView, backStandView, BACK_SEAT_ORDER, itemArt, emoteArt, ITEMS, EMOTES } from './agent-art.js';
import { RIG, PARTS, IDX, HIP_H, WALK_SPEED, ACTIONS, STAND_ACTIONS, SIT_ACTIONS, Ctx, newPose, blendPose, smooth } from './agent-motion.js';

export { RIG, ITEMS, EMOTES, STAND_ACTIONS, SIT_ACTIONS, WALK_SPEED, HIP_H };

/** Named joints of the seated back view, local units (origin = seat centre). */
export const PIVOTS = {
  hip: [0, -2],
  waist: [0, -46],
  neck: [0, -128],
  crown: [0, -200],
  shoulderL: [-44, -114],
  shoulderR: [44, -114],
  elbowL: [-58, -60],
  elbowR: [58, -60],
  wristL: [-36, -88],
  wristR: [72, -90],
  handR: [73.5, -94],
  hipL: [-22, -4],
  hipR: [22, -4],
  kneeL: [-24, -18],
  kneeR: [24, -18],
  ankleL: [-24, -18],
  ankleR: [24, -18],
};

/** Draw order of the seated back view: far things first. */
export const PART_ORDER = BACK_SEAT_ORDER;

/** Identity, by agent: hair shape and clothes carry it from behind, the face from the front. */
export const LOOKS = {
  erwin: {
    skin: '#f6d3bc', skinShade: '#dca395',
    hair: '#4a3222', hairShade: '#2e2133', hairHi: '#7a5538', hairStyle: 'short',
    top: '#3f7d5a', topShade: '#2c5752', topHi: '#5f9e78',
    sleeve: '#fbfaf6', sleeveShade: '#d3d6e2', forearm: 'skin', collar: '#fbfaf6',
    extra: 'glasses',
    iris: '#5b3a24', irisHi: '#b07f4f',
    legwear: 'trousers', pants: '#4a4f63', pantsShade: '#363a55',
    shoe: '#7a4e33', shoeShade: '#5a3a2c', shoeHi: '#b07f58', sole: '#3b2a22',
    mug: '#f4ede0', mugBand: '#3f7d5a', book: '#b5523b',
  },
  joy: {
    skin: '#f8d6c0', skinShade: '#e0a597',
    hair: '#8a4b2f', hairShade: '#5b2f41', hairHi: '#b9714a', hairStyle: 'bob',
    top: '#f08a6c', topShade: '#c4607a', topHi: '#f7a98f',
    sleeve: '#f08a6c', sleeveShade: '#c4607a', forearm: 'sleeve', collar: '#fbf1dc',
    extra: 'clip-pencil',
    iris: '#7a4a2a', irisHi: '#d39a5e',
    legwear: 'skirt', pants: '#5a6b8f', pantsShade: '#43507a', tights: '#5a4e6e', tightsShade: '#43395a',
    shoe: '#8a3b45', shoeShade: '#6a2e3c', shoeHi: '#c26a72', sole: '#4a2a30',
    mug: '#f08a6c', mugBand: '#fbf1dc', book: '#f2b33d',
  },
  ymir: {
    skin: '#f7dccb', skinShade: '#ddaa9e',
    hair: '#eef2f8', hairShade: '#b6bfdc', hairHi: '#ffffff', hairStyle: 'long',
    top: '#7fb8e0', topShade: '#557fba', topHi: '#a9d3ef',
    sleeve: '#7fb8e0', sleeveShade: '#557fba', forearm: 'sleeve', collar: '#557fba',
    extra: 'headset',
    iris: '#4a86c5', irisHi: '#a9dcf7',
    legwear: 'trousers', pants: '#3e4a66', pantsShade: '#2c3552',
    shoe: '#f4f6fb', shoeShade: '#c9d3ea', shoeHi: '#ffffff', sole: '#7fb8e0',
    mug: '#dff1ff', mugBand: '#7fb8e0', book: '#557fba',
  },
};

// ---------------------------------------------------------------------------
// Back view, seated

function backParts(look) {
  const L = look;
  const parts = {};
  const rims = {};
  const S = { 'stroke-width': 2.2 };

  // Legs: tucked forward under the desk, hidden by the body from behind.
  parts.legs = path('M-40,-2C-40,-14 -30,-22 -20,-22H20C30,-22 40,-14 40,-2Z', L.top === '#3f7d5a' ? '#4a4f63' : L.top === '#f08a6c' ? '#5a6b8f' : '#3e4a66', S);

  // Forearms and hands (behind the torso; the right one reaches the mouse).
  const forearmFill = L.forearm === 'skin' ? L.skin : L.sleeve;
  const lower = (side) => {
    const [ex, ey] = PIVOTS[side < 0 ? 'elbowL' : 'elbowR'];
    const [wx, wy] = PIVOTS[side < 0 ? 'wristL' : 'wristR'];
    let s = path(capsule(ex, ey, wx, wy, 9, 7.5), forearmFill, S);
    if (L.forearm === 'sleeve') {
      const cx = ex + (wx - ex) * 0.82, cy = ey + (wy - ey) * 0.82;
      s += path(capsule(cx, cy, ex + (wx - ex) * 0.97, ey + (wy - ey) * 0.97, 8.4, 8), L.sleeveShade, { 'stroke-width': 1.6 });
    } else {
      s += path(capsule(ex, ey, ex + (wx - ex) * 0.5, ey + (wy - ey) * 0.5, 9, 8.2), L.skinShade, { stroke: 'none', opacity: 0.35 });
    }
    s += ellipse(wx + side * 1.5, wy - 4, 7.5, 8.5, L.skin, { 'stroke-width': 2 });
    s += path(`M${n(wx + side * 1.5 - 4)},${n(wy - 9)}q4,-3 8,0`, 'none', { stroke: L.skinShade, 'stroke-width': 1.3 });
    return s;
  };
  parts.armL_lower = lower(-1);
  parts.armR_lower = lower(1);

  // Torso: clothes from behind.
  {
    let s = '';
    if (L.extra === 'glasses') {
      // White shirt, then the green sweater vest with ribbed armholes and hem.
      s += path(TORSO, L.sleeve, S);
      s += path('M-34,-125C-36,-112 -42,-100 -44,-84C-46,-64 -44,-40 -45,-2H45C44,-40 46,-64 44,-84C42,-100 36,-112 34,-125C20,-128 -20,-128 -34,-125Z', L.top, S);
      s += path('M-45,-12H45V-2H-45Z', L.topShade, { 'stroke-width': 1.8 });
      for (let x = -40; x <= 40; x += 6) s += line(x, -11, x, -3, L.topHi, { stroke: L.topHi, 'stroke-width': 1.2 });
      s += path('M-34,-125C-36,-112 -42,-100 -44,-84', 'none', { stroke: L.topHi, 'stroke-width': 3 });
      s += path('M34,-125C36,-112 42,-100 44,-84', 'none', { stroke: L.topHi, 'stroke-width': 3 });
      // Two soft cables of knit down the back.
      for (const cx of [-14, 14]) s += path(`M${cx},-118C${cx - 4},-108 ${cx + 4},-100 ${cx},-90C${cx - 4},-80 ${cx + 4},-72 ${cx},-62C${cx - 4},-52 ${cx + 4},-44 ${cx},-34`, 'none', { stroke: L.topShade, 'stroke-width': 1.6, opacity: 0.8 });
      s += path('M-44,-84C-42,-60 -40,-30 -42,-14', 'none', { stroke: L.topShade, 'stroke-width': 5, opacity: 0.5 });
    } else {
      s += path(TORSO, L.top, S);
      s += path('M-46,-12H46V-2H-46Z', L.topShade, { 'stroke-width': 1.8 });
      for (let x = -42; x <= 42; x += 6) s += line(x, -11, x, -3, L.topHi, { stroke: L.topHi, 'stroke-width': 1.1 });
      s += line(0, -124, 0, -14, L.topShade, { stroke: L.topShade, 'stroke-width': 1.4, opacity: 0.7 });
      s += path('M-46,-56C-43,-40 -46,-24 -46,-14L-34,-14C-36,-30 -36,-46 -40,-60Z', L.topShade, { stroke: 'none', opacity: 0.5 });
      if (L.extra === 'clip-pencil') for (let i = 0; i < 18; i++) s += circle(-38 + ((i * 23) % 76), -110 + ((i * 37) % 90), 1.1, L.topHi, { stroke: 'none' });
    }
    // Shoulder light from the window behind them.
    s += path('M-12,-128C-28,-127 -45,-124 -51,-113', 'none', { stroke: '#ffffff', 'stroke-width': 2.2, opacity: 0.35 });
    s += path('M12,-128C28,-127 45,-124 51,-113', 'none', { stroke: '#ffffff', 'stroke-width': 2.2, opacity: 0.35 });
    parts.torso = s;
    rims.torso = path('M-51,-113C-45,-124 -28,-127 -12,-128M12,-128C28,-127 45,-124 51,-113', 'none');
  }

  // Upper arms (sleeves) at the sides.
  const upper = (side) => {
    const [sx, sy] = PIVOTS[side < 0 ? 'shoulderL' : 'shoulderR'];
    const [ex, ey] = PIVOTS[side < 0 ? 'elbowL' : 'elbowR'];
    let s = path(capsule(sx, sy, ex, ey, 13, 10.5), L.sleeve, S);
    s += path(capsule(sx + side * 4, sy + 6, ex + side * 2, ey, 7, 6), L.sleeveShade, { stroke: 'none', opacity: 0.45 });
    if (L.forearm === 'skin') {
      // Rolled shirt sleeve: a band at the elbow.
      const bx = sx + (ex - sx) * 0.82, by = sy + (ey - sy) * 0.82;
      s += path(capsule(bx, by, ex + (ex - sx) * 0.08, ey + (ey - sy) * 0.08, 12, 11.5), L.sleeve, { 'stroke-width': 2 });
      s += line(bx - 9, by + 3, bx + 9, by - 1, L.sleeveShade, { stroke: L.sleeveShade, 'stroke-width': 1.4 });
    }
    return s;
  };
  parts.armL_upper = upper(-1);
  parts.armR_upper = upper(1);
  rims.armL_upper = path(`M${PIVOTS.shoulderL[0] - 12},${PIVOTS.shoulderL[1] + 2}L${PIVOTS.elbowL[0] - 10},${PIVOTS.elbowL[1] - 2}`, 'none');
  rims.armR_upper = path(`M${PIVOTS.shoulderR[0] + 12},${PIVOTS.shoulderR[1] + 2}L${PIVOTS.elbowR[0] + 10},${PIVOTS.elbowR[1] - 2}`, 'none');

  // Head: neck, ears, hair, and each one's accessories.
  {
    let s = '';
    s += path('M-11,-146V-124C-6,-120 6,-120 11,-124V-146Z', L.skin, S);
    s += path('M-11,-138C-4,-132 4,-132 11,-138V-146H-11Z', L.skinShade, { stroke: 'none', opacity: 0.6 });
    // Collar at the base of the neck.
    if (L.extra === 'glasses') {
      s += path('M-16,-126C-12,-136 12,-136 16,-126L13,-122C8,-128 -8,-128 -13,-122Z', L.collar, { 'stroke-width': 1.8 });
    } else if (L.extra === 'clip-pencil') {
      s += path('M-20,-125C-16,-134 -4,-136 0,-130C4,-136 16,-134 20,-125C14,-120 4,-122 0,-126C-4,-122 -14,-120 -20,-125Z', L.collar, { 'stroke-width': 1.8 });
    } else {
      s += path('M-17,-124V-136C-8,-140 8,-140 17,-136V-124C8,-128 -8,-128 -17,-124Z', L.collar, { 'stroke-width': 1.8 });
    }
    const ear = (side) => {
      let e = ellipse(side * 47, -170, 8, 12.5, L.skin, { 'stroke-width': 2 });
      e += path(`M${side * 47},-178q${side * 4},6 0,14`, 'none', { stroke: L.skinShade, 'stroke-width': 1.6 });
      return e;
    };
    let hair = '';
    let front = '';
    let rim = '';
    if (L.hairStyle === 'short') {
      s += ear(-1) + ear(1);
      hair += path('M-48,-178C-52,-206 -32,-236 0,-236C32,-236 52,-206 48,-178C47,-166 42,-156 36,-150C26,-146 16,-150 8,-146C4,-150 -4,-150 -8,-146C-16,-150 -26,-146 -36,-150C-42,-156 -47,-166 -48,-178Z', L.hair, S);
      hair += path('M-44,-170C-42,-160 -38,-154 -34,-150C-24,-147 -14,-150 -8,-146L-6,-160C-20,-162 -34,-164 -44,-170Z', L.hairShade, { stroke: 'none', opacity: 0.55 });
      // Crown whorl and combed strands.
      for (const [d, w] of [['M6,-214C-14,-210 -30,-196 -38,-176', 1.4], ['M6,-214C-2,-200 -8,-182 -10,-160', 1.4], ['M6,-214C18,-204 26,-188 30,-166', 1.4], ['M6,-214C28,-214 40,-200 44,-184', 1.3]]) hair += path(d, 'none', { stroke: L.hairShade, 'stroke-width': w });
      hair += path('M-30,-218C-16,-230 16,-230 30,-218C20,-222 12,-214 2,-222C-6,-214 -18,-224 -30,-218Z', L.hairHi, { stroke: 'none', opacity: 0.9 });
      // Glasses: the temples over the ears.
      for (const side of [-1, 1]) {
        front += path(`M${side * 40},-180L${side * 52},-177Q${side * 55},-170 ${side * 51},-163`, 'none', { stroke: '#2b2522', 'stroke-width': 2.4 });
        front += path(`M${side * 40},-180L${side * 52},-177`, 'none', { stroke: '#c9a25a', 'stroke-width': 1 });
      }
      rim = path('M-48,-178C-52,-206 -32,-236 0,-236C32,-236 52,-206 48,-178', 'none');
    } else if (L.hairStyle === 'bob') {
      s += ear(-1);
      hair += path('M-52,-176C-56,-208 -34,-238 0,-238C34,-238 56,-208 52,-176C51,-160 50,-146 46,-136C38,-132 30,-138 22,-134C14,-138 6,-133 -2,-136C-10,-132 -18,-138 -26,-134C-34,-138 -42,-132 -48,-136C-52,-146 -51,-160 -52,-176Z', L.hair, S);
      // The right side tucked behind the ear.
      hair += path('M-40,-196C-44,-186 -42,-176 -38,-170C-40,-162 -42,-150 -44,-140', 'none', { stroke: L.hairShade, 'stroke-width': 1.6 });
      s += ''; // (ear drawn under the hair; re-drawn in front below)
      hair += path('M-48,-160C-40,-150 -30,-146 -20,-148C-10,-150 0,-146 10,-150C20,-146 30,-150 40,-148L46,-138C38,-132 30,-138 22,-134C14,-138 6,-133 -2,-136C-10,-132 -18,-138 -26,-134C-34,-138 -42,-132 -48,-136Z', L.hairShade, { stroke: 'none', opacity: 0.6 });
      for (const d of ['M-2,-232C-20,-222 -36,-200 -42,-170', 'M-2,-232C-8,-210 -12,-180 -12,-150', 'M-2,-232C14,-214 22,-190 24,-154', 'M-30,-178C-36,-160 -40,-148 -42,-138']) hair += path(d, 'none', { stroke: L.hairShade, 'stroke-width': 1.4 });
      hair += path('M-34,-220C-20,-232 20,-232 34,-220C24,-224 14,-216 4,-224C-6,-216 -22,-226 -34,-220Z', L.hairHi, { stroke: 'none', opacity: 0.9 });
      // Ear in front of the tucked hair, the pencil, the yellow clip.
      // Seen from behind, her left ear (and the pencil) is on the viewer's left: mirror it all.
      let ears = ellipse(47, -170, 8, 12.5, L.skin, { 'stroke-width': 2 });
      ears += path('M47,-178q4,6 0,14', 'none', { stroke: L.skinShade, 'stroke-width': 1.6 });
      ears += path('M30,-190L62,-172L60,-168L28,-186Z', '#f5c542', { 'stroke-width': 1.6 });
      ears += path('M58,-174L66,-169L64,-165L56,-170Z', '#f49ab0', { 'stroke-width': 1.4 });
      ears += path('M30,-190L28,-186L24,-190Z', '#e8c9a0', { 'stroke-width': 1.2 });
      ears += path('M-40,-204L-22,-212L-20,-206L-38,-198Z', '#f5c542', { 'stroke-width': 1.6 });
      ears += circle(-30, -205, 2.4, '#fff3b0', { stroke: 'none' });
      front += `<g transform="scale(-1,1)">${ears}</g>`;
      rim = path('M-52,-176C-56,-208 -34,-238 0,-238C34,-238 56,-208 52,-176', 'none');
    } else {
      // Long silver-white hair: a rounded crown, narrow at the nape so the
      // jacket's shoulders show, then falling in pointed locks behind the chair.
      const tips = [[58, -64], [55, -40], [48, -54], [42, -30], [34, -50], [26, -28], [18, -46], [10, -28], [2, -48], [-6, -28], [-14, -46], [-22, -28], [-30, -50], [-38, -30], [-44, -54], [-52, -40], [-58, -64]];
      const tipPath = tips.map(([x, y]) => `L${x},${y}`).join('');
      const outline = `M-50,-182C-54,-212 -32,-240 0,-240C32,-240 54,-212 50,-182C49,-160 44,-142 43,-128C46,-108 56,-86 58,-60${tipPath}C-56,-86 -46,-108 -43,-128C-44,-142 -49,-160 -50,-182Z`;
      hair += path(outline, L.hair, S);
      // Lilac shade low down and in a soft parting from the crown.
      hair += path(`M-57,-74C-36,-84 -18,-76 0,-82C18,-76 36,-84 57,-74L58,-60${tipPath}Z`, L.hairShade, { stroke: 'none', opacity: 0.75 });
      hair += path('M-2,-232C-6,-200 -8,-160 -4,-120C-2,-100 -6,-80 -4,-60C2,-80 6,-100 4,-120C8,-160 6,-200 2,-232Z', L.hairShade, { stroke: 'none', opacity: 0.55 });
      for (const d of ['M-8,-236C-30,-218 -40,-180 -38,-140C-40,-110 -48,-80 -44,-50', 'M-6,-236C-16,-200 -22,-150 -20,-110C-20,-80 -16,-56 -14,-40', 'M6,-236C16,-200 22,-150 20,-110C20,-80 16,-56 18,-40', 'M8,-236C30,-218 40,-180 38,-140C40,-110 48,-80 44,-50']) hair += path(d, 'none', { stroke: L.hairShade, 'stroke-width': 1.5 });
      // The shine across the crown.
      hair += path('M-36,-216C-24,-228 24,-228 36,-216L30,-210C24,-216 18,-214 12,-219C6,-212 -4,-214 -10,-219C-16,-212 -26,-216 -30,-210Z', L.hairHi, { stroke: '#c9d3ea', 'stroke-width': 1 });
      // Headset: band over the crown, ear cups with a snowflake, a mic boom.
      front += path('M-52,-174C-58,-212 -34,-244 0,-244C34,-244 58,-212 52,-174', 'none', { stroke: '#2b2522', 'stroke-width': 6.5 });
      front += path('M-52,-174C-58,-212 -34,-244 0,-244C34,-244 58,-212 52,-174', 'none', { stroke: '#3b4556', 'stroke-width': 3.6 });
      for (const side of [-1, 1]) {
        front += path(`M${side * 46 - 9},-186h18a4,4 0 0 1 4,4v22a4,4 0 0 1 -4,4h-18a4,4 0 0 1 -4,-4v-22a4,4 0 0 1 4,-4z`, '#7fb8e0', { 'stroke-width': 2 });
        front += path(`M${side * 46 - 5},-182h10v18h-10z`, '#557fba', { stroke: 'none' });
      }
      for (let i = 0; i < 3; i++) {
        const a = (i * Math.PI) / 3;
        front += line(46 - Math.cos(a) * 4.5, -173 - Math.sin(a) * 4.5, 46 + Math.cos(a) * 4.5, -173 + Math.sin(a) * 4.5, '#ffffff', { stroke: '#ffffff', 'stroke-width': 1.3 });
      }
      front += path('M-50,-164C-46,-150 -34,-142 -22,-140', 'none', { stroke: '#2b2522', 'stroke-width': 3.6 });
      front += path('M-50,-164C-46,-150 -34,-142 -22,-140', 'none', { stroke: '#3b4556', 'stroke-width': 1.6 });
      rim = path('M-50,-182C-54,-212 -32,-240 0,-240C32,-240 54,-212 50,-182C49,-160 44,-142 43,-128C46,-108 56,-86 58,-60', 'none');
    }
    parts.head = s + hair + front;
    rims.head = rim;
  }
  return { parts, rims };
}

export const VIEWS = { back: backParts, front: frontView, side: sideView };

export const VIEW_IDS = ['back', 'front', 'left', 'right'];
export const ALL_ACTIONS = [...STAND_ACTIONS, ...SIT_ACTIONS];

/** Blend time between two actions, seconds. */
const BLEND = 0.25;
/** Emote bubbles are drawn 64 x 48 units; this sizes them against the head. */
const EMOTE_SCALE = 1.3;

/** The art, pivots and draw order for a view and a stance. */
function build(look, view, stance) {
  if (view === 'left' || view === 'right') return sideView(look, view);
  if (view === 'front') return frontView(look, stance);
  const seated = backParts(look);
  if (stance === 'sit') return { parts: seated.parts, rims: seated.rims, piv: PIVOTS, order: BACK_SEAT_ORDER };
  return backStandView(look, seated);
}

// ---------------------------------------------------------------------------
// The rig: 2D affine matrices [a b c d e f] composed down the parent chain.

const mul = (a, b) => [
  a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
  a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
  a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5],
];

/** T(pivot + d) * R(rot) * T(-pivot). */
function localM(px, py, rot, dx, dy) {
  const r = (rot * Math.PI) / 180;
  const c = Math.cos(r), s = Math.sin(r);
  return [c, s, -s, c, px + dx - (c * px - s * py), py + dy - (s * px + c * py)];
}

const RIG_KEYS = Object.keys(RIG);
const ZERO = [0, 0];
const fmt = (v) => +v.toFixed(3);
const backOut = (k) => 1 + 2.70158 * (k - 1) ** 3 + 1.70158 * (k - 1) ** 2;
const mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
let warned = 0;
function warn(...a) { if (warned++ < 5) console.warn('agents:', ...a); }

/** Build one character in `parent` (an actors layer, or any positioned box). */
export function createAgent(parent, id) {
  const look = LOOKS[id];
  const el = document.createElement('div');
  el.className = 'actor agent';
  el.dataset.id = id;
  if (ROSTER[id]) el.title = `${ROSTER[id].name} · ${ROSTER[id].role}`;
  parent.appendChild(el);

  const ctx = new Ctx();
  const cur = newPose();
  const from = newPose();
  let piv = PIVOTS, baseOrder = BACK_SEAT_ORDER, top = null;
  let groups = {}, faceEls = {}, flipG = [], rimSvg = null, emoteG = null, dropsG = null, dropEls = [];
  let lastTf = {};
  let blendK = 1, turnK = 1, rim = 0, itemMode = '';
  const face = { eyes: '', mouth: '' };
  let blinkIn = 1 + Math.random() * 3, blinkLeft = 0;
  const em = { kind: null, left: 0, k: 0, out: false, outK: 0 };
  let lastPos = null;

  const agent = {
    id,
    el,
    look,
    view: 'back',
    stance: 'sit',
    action: 'sit-type',
    opts: {},
    item: 'none',
    /** Natural walking speed, world px/s at scale 1. */
    walkSpeed: WALK_SPEED,
    walkPhase: 0,
    phase: Math.random() * 10,
    t: 0,
    lastT: 0,
    _moved: 0,
    /** Set by behavior.js while it drives this agent. Informational only: the
     * agent still animates its own action every frame (PLAN.md, Agent API). */
    controlled: false,
    /** Escape hatch: while true, agents.js leaves this agent's pose alone. */
    frozen: false,
    home: null,
    homeStand: null,

    /** Put the origin (feet standing, seat centre sitting) at world (x, y), scale s, stacked at z. */
    place(x, y, s, z) {
      if (lastPos) agent._moved += Math.hypot(x - lastPos.x, y - lastPos.y) / Math.max(0.05, s);
      lastPos = { x, y };
      el.style.transform = `translate(${n(x)}px, ${n(y)}px) scale(${s.toFixed(4)})`;
      if (z !== undefined) el.style.zIndex = String(Math.round(z));
    },

    /** 'back' | 'front' | 'left' | 'right'. */
    setView(v) {
      if (!VIEW_IDS.includes(v)) { warn('unknown view', v); return; }
      if (v === agent.view) return;
      const wasSide = agent.view === 'left' || agent.view === 'right';
      agent.view = v;
      turnK = 0;
      if (wasSide && (v === 'left' || v === 'right')) {
        for (const fg of flipG) {
          if (v === 'left') fg.setAttribute('transform', 'scale(-1,1)');
          else fg.removeAttribute('transform');
        }
        return;
      }
      rebuild();
    },

    /** Loop an action until the next play(). Same action again: only merges opts. */
    play(action, opts = {}) {
      if (!ACTIONS[action]) {
        warn('unknown action', action);
        action = agent.stance === 'sit' ? 'sit-idle' : 'stand-idle';
      }
      // 'drink' stands; behavior.js asks for 'sit-drink' when seated.
      if (action === agent.action) { Object.assign(agent.opts, opts); return; }
      from.set(cur);
      blendK = 0;
      agent.t = 0;
      agent.action = action;
      agent.opts = { ...opts };
      const stance = SIT_ACTIONS.includes(action) ? 'sit' : 'stand';
      if (stance !== agent.stance) { agent.stance = stance; rebuild(); }
    },

    /** 'none' | 'mug' | 'can' | 'book' | 'papers' | 'snack'. */
    hold(item) {
      if (!ITEMS.includes(item)) item = 'none';
      if (item === agent.item) return;
      agent.item = item;
      renderItem();
    },

    /** A bubble over the head for `seconds` (default 3; Infinity keeps it); null clears it. */
    emote(kind, seconds = 3) {
      if (kind == null) { if (em.kind) em.out = true; return; }
      if (!EMOTES.includes(kind)) { warn('unknown emote', kind); return; }
      const secs = seconds == null ? 3 : seconds;
      if (em.kind === kind && !em.out) { em.left = secs; return; }
      Object.assign(em, { kind, left: secs, k: 0, out: false, outK: 0 });
      renderEmote();
    },

    apply() { applyPose(); },

    /** Skip the blend and the turn squash: jump straight to the current action's pose. */
    snap() { blendK = 1; turnK = 1; em.k = 1; },

    setRim(v) {
      if (v > 0.01 && rim <= 0.01) lastTf = {};
      rim = v;
      if (rimSvg) rimSvg.style.opacity = v.toFixed(3);
    },

    /** One animation step (agents.js update calls it). */
    tick(dt, T, reduce) {
      if (agent.frozen) return;
      try {
        agent.t += dt;
        ctx.begin(agent, piv, agent.view, agent.stance, reduce ? 0 : T, reduce ? 1.5 : agent.t, dt, reduce);
        ACTIONS[agent.action](ctx);
        agent._moved = 0;
        if (blendK < 1) {
          blendK = reduce ? 1 : Math.min(1, blendK + dt / BLEND);
          blendPose(cur, from, ctx.p, smooth(blendK));
        } else cur.set(ctx.p);
        if (turnK < 1) turnK = reduce ? 1 : Math.min(1, turnK + dt / 0.2);
        const tp = ctx.top;
        if ((tp ? tp.join() : '') !== (top ? top.join() : '')) { top = tp; reorder(); }
        if (ctx.itemMode !== itemMode) { itemMode = ctx.itemMode; renderItem(); }
        let eyes = ctx.eyes;
        if (!reduce) {
          blinkIn -= dt;
          if (blinkIn <= 0) {
            blinkLeft = 0.13;
            blinkIn = Math.random() < 0.2 ? 0.28 : 2.2 + Math.random() * 4;
          }
          if (blinkLeft > 0) { blinkLeft -= dt; if (eyes === 'open') eyes = 'closed'; }
        }
        setFace(eyes, ctx.mouth);
        const B = applyPose();
        tickDrops(ctx.drops && agent.item === 'can' && !reduce);
        tickEmote(dt, B, reduce);
      } catch (err) {
        warn(id, err);
      }
    },
  };

  function rebuild() {
    const b = build(look, agent.view, agent.stance);
    piv = b.piv;
    baseOrder = b.order;
    top = null;
    const flip = agent.view === 'left' ? ' transform="scale(-1,1)"' : '';
    const box = 'width="360" height="600" viewBox="-180 -520 360 600" style="left:-180px;top:-520px"';
    let body = `<svg class="tg body" ${box}><g class="flip"${flip}${attrs(ink(2.2))}>`;
    let rimS = `<svg class="rim" ${box} aria-hidden="true"><g class="flip"${flip} fill="none" stroke="#d9f2ff" stroke-width="3" stroke-linecap="round">`;
    for (const name of baseOrder) {
      body += `<g data-part="${name}">${b.parts[name] || ''}</g>`;
      rimS += `<g data-part="${name}">${b.rims[name] || ''}</g>`;
    }
    el.innerHTML = `${body}</g></svg>${rimS}</g></svg><svg class="emote-svg" ${box} aria-hidden="true"><g class="emote" display="none"></g></svg>`;
    rimSvg = el.querySelector('svg.rim');
    rimSvg.style.opacity = rim.toFixed(3);
    flipG = [...el.querySelectorAll('g.flip')];
    groups = {};
    for (const name of RIG_KEYS) groups[name] = [...el.querySelectorAll(`[data-part="${name}"]`)];
    faceEls = {};
    for (const f of el.querySelectorAll('[data-face]')) faceEls[f.dataset.face] = f;
    face.eyes = face.mouth = '';
    emoteG = el.querySelector('g.emote');
    lastTf = {};
    renderItem();
    renderEmote();
    applyPose();
  }

  function reorder() {
    const order = top ? [...baseOrder.filter((p) => !top.includes(p)), ...top] : baseOrder;
    for (const name of order) for (const gEl of groups[name] || []) gEl.parentNode.appendChild(gEl);
  }

  function renderItem() {
    const gEl = groups.item && groups.item[0];
    if (!gEl) return;
    gEl.innerHTML = agent.item === 'none' ? '' : itemArt(agent.item, itemMode, look, piv.handR || ZERO, agent.view);
    dropsG = gEl.querySelector('[data-drops]');
    dropEls = dropsG ? [...dropsG.children] : [];
  }

  function renderEmote() {
    if (!emoteG) return;
    emoteG.innerHTML = em.kind ? emoteArt(em.kind) : '';
    emoteG.setAttribute('display', em.kind ? 'inline' : 'none');
  }

  function setFace(eyes, mouth) {
    if (eyes !== face.eyes) {
      for (const e of ['open', 'closed', 'happy']) faceEls[`eyes-${e}`]?.setAttribute('display', e === eyes ? 'inline' : 'none');
      face.eyes = eyes;
    }
    if (mouth !== face.mouth) {
      for (const m of ['smile', 'open', 'o']) faceEls[`mouth-${m}`]?.setAttribute('display', m === mouth ? 'inline' : 'none');
      face.mouth = mouth;
    }
  }

  /** Compose the rig and write every part's transform. Returns the bone matrices. */
  function applyPose() {
    const B = {};
    const ri = IDX.root;
    const baseY = agent.stance === 'stand' ? -HIP_H : 0;
    let rootM = localM(0, 0, cur[ri], cur[ri + 1], cur[ri + 2]);
    // A quick squash while turning round sells the swap of drawings.
    const sx = cur[ri + 3] * (turnK < 1 ? 0.88 + 0.12 * smooth(turnK) : 1);
    if (sx !== 1 || cur[ri + 4] !== 1) rootM = mul(rootM, [sx, 0, 0, cur[ri + 4], 0, 0]);
    rootM = mul(rootM, [1, 0, 0, 1, 0, baseY]);
    // The held item stays upright, then tilts by its own pose.
    const upright = -(cur[ri] + cur[IDX.torso] + cur[IDX.armR_upper] + cur[IDX.armR_lower]);
    const rimOn = rim > 0.01;
    for (const name of RIG_KEYS) {
      const { parent, pivot } = RIG[name];
      const pv = piv[pivot] || ZERO;
      const i = IDX[name];
      let base = rootM;
      if (parent) {
        base = B[parent];
        const pi = IDX[parent];
        const psx = cur[pi + 3], psy = cur[pi + 4];
        if (psx !== 1 || psy !== 1) {
          // Scales are not inherited, but the child's pivot follows the scaled parent.
          const pp = piv[RIG[parent].pivot] || ZERO;
          base = mul(base, [1, 0, 0, 1, (pv[0] - pp[0]) * (psx - 1), (pv[1] - pp[1]) * (psy - 1)]);
        }
      }
      const bone = mul(base, localM(pv[0], pv[1], cur[i] + (name === 'item' ? upright : 0), cur[i + 1], cur[i + 2]));
      B[name] = bone;
      const ssx = cur[i + 3], ssy = cur[i + 4];
      const m = ssx !== 1 || ssy !== 1 ? mul(bone, [ssx, 0, 0, ssy, pv[0] * (1 - ssx), pv[1] * (1 - ssy)]) : bone;
      if (!m.every(Number.isFinite)) { warn('bad matrix', id, name); continue; }
      const tf = `matrix(${m.map(fmt).join(' ')})`;
      if (tf === lastTf[name]) continue;
      lastTf[name] = tf;
      const gs = groups[name];
      if (!gs) continue;
      gs[0].setAttribute('transform', tf);
      if (rimOn && gs[1]) gs[1].setAttribute('transform', tf);
    }
    return B;
  }

  function tickDrops(on) {
    if (!dropsG) return;
    dropsG.setAttribute('display', on ? 'inline' : 'none');
    if (!on) return;
    // World "down" seen from the item's own (tilted) frame.
    const a = (cur[IDX.item] * Math.PI) / 180;
    const dx = Math.sin(a), dy = Math.cos(a);
    const [hx, hy] = piv.handR || ZERO;
    const ox = hx + 55, oy = hy - 2;
    dropEls.forEach((p, i) => {
      const u = (agent.t * 1.8 + i / 3) % 1;
      const d = 3 + u * 46;
      const side = (i - 1) * 3 * u;
      p.setAttribute('transform', `translate(${n(ox + dx * d + dy * side)},${n(oy + dy * d - dx * side)})`);
      p.setAttribute('opacity', (1 - u * u).toFixed(2));
    });
  }

  function tickEmote(dt, B, reduce) {
    if (!emoteG || !em.kind) return;
    if (em.left !== Infinity) { em.left -= dt; if (em.left <= 0) em.out = true; }
    let sc;
    if (em.out) {
      em.outK += dt / 0.2;
      if (em.outK >= 1 || reduce) { em.kind = null; renderEmote(); return; }
      sc = 1 - smooth(em.outK);
    } else {
      em.k = reduce ? 1 : Math.min(1, em.k + dt / 0.3);
      sc = em.k < 1 ? backOut(em.k) : 1;
    }
    const hb = B.head;
    const px = (piv.neck || ZERO)[0], py = -258;
    let x = hb[0] * px + hb[2] * py + hb[4];
    const y = hb[1] * px + hb[3] * py + hb[5];
    if (agent.view === 'left') x = -x;
    const bob = reduce ? 0 : 2 * Math.sin(agent.t * 2.4);
    emoteG.setAttribute('transform', `translate(${n(x + 16)},${n(y - 2 + bob)}) scale(${(sc * EMOTE_SCALE).toFixed(3)})`);
  }

  rebuild();
  return agent;
}

/** The per-frame driver for a list of agents: 30 fps, walkers every frame. */
export function makeUpdater(list) {
  let T = 0;
  let acc = 0;
  return function update(dt) {
    T += dt;
    acc += dt;
    const frame = acc >= 1 / 30;
    if (frame) acc = 0;
    const reduce = mq.matches;
    for (const a of list) {
      if (frame || (!reduce && a.action === 'walk')) {
        a.tick(Math.min(0.25, T - a.lastT), T, reduce);
        a.lastT = T;
      }
    }
  };
}

// ---------------------------------------------------------------------------

/** Build the three agents, seated and typing at their desks. */
export function createAgents(actorsEl) {
  const agents = {};
  for (const id of AGENT_IDS) {
    const a = createAgent(actorsEl, id);
    const slot = DESK_SLOTS.find((d) => d.id === id);
    const [x, y, s] = project(slot.x, DESK.seatY, DESK.seatZ);
    const z = project(0, 0, DESK.seatZ)[1];
    a.home = { x, y, s, z };
    // Where to stand to sit down or after getting up: just behind the chair.
    const [hx, hy, hs] = project(slot.x, 0, DESK.seatZ + 0.42);
    a.homeStand = { x: hx, y: hy, s: hs, z: hy };
    a.place(x, y, s, z);
    a.play('sit-type');
    agents[id] = a;
  }
  const list = Object.values(agents);
  const update = makeUpdater(list);

  // The agents get their own, gentler tint (#tint-agent, see office.css): the
  // room's night matrix is eased halfway back to neutral, saturation is held
  // up, and a warm key from the monitor and desk lamp is added on top. They
  // stay in the night mood but remain the stars of the scene.
  const NS = 'http://www.w3.org/2000/svg';
  const fsvg = document.createElementNS(NS, 'svg');
  fsvg.setAttribute('width', '0');
  fsvg.setAttribute('height', '0');
  fsvg.setAttribute('aria-hidden', 'true');
  fsvg.style.cssText = 'position:absolute;width:0;height:0;pointer-events:none';
  fsvg.innerHTML = '<defs><filter id="tint-agent" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB"><feColorMatrix id="tint-agent-matrix" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 1 0"/></filter></defs>';
  actorsEl.parentNode.appendChild(fsvg);
  const agentMatrix = fsvg.querySelector('#tint-agent-matrix');

  function setState(st) {
    const p = st.palette;
    for (const a of list) a.setRim(p.rim * 0.9);
    const ease = (t) => 1 - (1 - t) * 0.5;
    const dark = 1 - (p.tint[0] + p.tint[1] + p.tint[2]) / 3;
    const s = 1 + (p.sat - 1) * 0.2 + 0.28 * dark;
    const lr = 0.2126 * (1 - s), lg = 0.7152 * (1 - s), lb = 0.0722 * (1 - s);
    const key = Math.min(1, p.lamps * 0.6 + p.screens * 0.4) * dark; // warm key strength
    const off = [0.075 * key, 0.05 * key, 0.012 * key];
    const rows = p.tint.map((t, i) => {
      const k = ease(t);
      const r = [lr + (i === 0 ? s : 0), lg + (i === 1 ? s : 0), lb + (i === 2 ? s : 0)].map((v) => (v * k).toFixed(4));
      return `${r.join(' ')} 0 ${off[i].toFixed(4)}`;
    });
    agentMatrix.setAttribute('values', `${rows.join('  ')}  0 0 0 1 0`);
  }

  return { agents, update, setState, PIVOTS, RIG, ACTIONS: ALL_ACTIONS, ITEMS, EMOTES, VIEWS: VIEW_IDS };
}
