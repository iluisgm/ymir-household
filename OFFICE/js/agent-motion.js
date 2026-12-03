// agent-motion.js — the characters' rig, the pose maths and every action.
//
// A pose is a flat array, five channels per part (rot in degrees, dx, dy,
// sx, sy) in PARTS order; the last part is the root (the whole body about
// its origin). Rotations and offsets are inherited down the rig, scales are
// not: a foreshortened upper arm moves the elbow but never squashes the hand
// or the mug in it (agents.js `apply`).
//
// Parts are authored in HIP space (hip pivot near y = 0, 270 units per
// metre). Standing, the root lifts them HIP_H above the feet; seated, the
// hip sits on the origin (the seat centre).
//
// Rotation: positive is clockwise on screen. A side view faces RIGHT
// (+x is forward); 'left' is the same art mirrored by agents.js.

export const RIG = {
  legs: { parent: null, pivot: 'hip' },
  thighL: { parent: null, pivot: 'hipL' },
  shinL: { parent: 'thighL', pivot: 'kneeL' },
  footL: { parent: 'shinL', pivot: 'ankleL' },
  thighR: { parent: null, pivot: 'hipR' },
  shinR: { parent: 'thighR', pivot: 'kneeR' },
  footR: { parent: 'shinR', pivot: 'ankleR' },
  skirt: { parent: null, pivot: 'hip' },
  torso: { parent: null, pivot: 'hip' },
  head: { parent: 'torso', pivot: 'neck' },
  hairBack: { parent: 'head', pivot: 'crown' },
  armL_upper: { parent: 'torso', pivot: 'shoulderL' },
  armR_upper: { parent: 'torso', pivot: 'shoulderR' },
  armL_lower: { parent: 'armL_upper', pivot: 'elbowL' },
  armR_lower: { parent: 'armR_upper', pivot: 'elbowR' },
  item: { parent: 'armR_lower', pivot: 'handR' },
};

export const PARTS = [...Object.keys(RIG), 'root'];
export const IDX = Object.fromEntries(PARTS.map((p, i) => [p, i * 5]));

/** Hip pivot height above the soles when standing, local units. */
export const HIP_H = 168;
/** Natural walking speed, world px/s at scale 1 (= local units/s). ~0.85 m/s. */
export const WALK_SPEED = 230;
/** Step length at WALK_SPEED, local units. */
const STEP = 96;
/** Hip pivot to ankle with the leg straight. */
const LEG = 158;

export const STAND_ACTIONS = ['stand-idle', 'walk', 'look-out', 'use-counter', 'reach-low', 'reach-high', 'water', 'drink', 'stretch', 'wave', 'talk'];
export const SIT_ACTIONS = ['sit-idle', 'sit-type', 'sit-type-fast', 'sit-think', 'sleep-desk', 'sit-read', 'sit-drink'];

export function newPose() {
  const a = new Float64Array(PARTS.length * 5);
  for (let i = 0; i < PARTS.length; i++) { a[i * 5 + 3] = 1; a[i * 5 + 4] = 1; }
  return a;
}
const REST = newPose();

/** out = a + (b - a) * k, channel by channel. */
export function blendPose(out, a, b, k) {
  for (let i = 0; i < out.length; i++) out[i] = a[i] + (b[i] - a[i]) * k;
}

const { sin, cos, atan2, hypot, acos, max, min, abs, PI } = Math;
const TAU = PI * 2;
const R2D = 180 / PI;
export const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
export const smooth = (x) => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const wrap = (d) => ((((d + 180) % 360) + 360) % 360) - 180;
const mix = (a, b, k) => a + (b - a) * k;
const mixP = (A, B, k) => [mix(A[0], B[0], k), mix(A[1], B[1], k)];
/** A looping 0 → 1 → 0 envelope: rise a..b, hold b..c, fall c..d (fractions of `period`). */
function env(t, period, a, b, c, d) {
  const u = (((t % period) + period) % period) / period;
  if (u < a || u >= d) return 0;
  if (u < b) return smooth((u - a) / (b - a));
  if (u < c) return 1;
  return 1 - smooth((u - c) / (d - c));
}

/** Rotations that put bone chain S→E→W's end on target W (two-bone IK). */
function twoBone(c, upper, lower, sp, ep, wp, W, bend) {
  const P = c.P;
  const S = P[sp], E0 = P[ep], W0 = P[wp];
  const L1 = hypot(E0[0] - S[0], E0[1] - S[1]), L2 = hypot(W0[0] - E0[0], W0[1] - E0[1]);
  const r1 = atan2(E0[1] - S[1], E0[0] - S[0]), r2 = atan2(W0[1] - E0[1], W0[0] - E0[0]);
  const dx = W[0] - S[0], dy = W[1] - S[1];
  const d = clamp(hypot(dx, dy), abs(L1 - L2) + 0.5, L1 + L2 - 0.2);
  const a = atan2(dy, dx);
  const al = acos(clamp((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1));
  const a1 = a - bend * al;
  const ex = S[0] + cos(a1) * L1, ey = S[1] + sin(a1) * L1;
  const a2 = atan2(W[1] - ey, W[0] - ex);
  const up = wrap((a1 - r1) * R2D);
  c.p[IDX[upper]] = up;
  c.p[IDX[lower]] = wrap((a2 - r2) * R2D - up);
  return up + c.p[IDX[lower]];
}

/** Aim a chain at an elbow and a wrist target; bones foreshorten to fit (an arm coming toward the camera). */
function aimBones(c, upper, lower, sp, ep, wp, E, W) {
  const P = c.P;
  const S = P[sp], E0 = P[ep], W0 = P[wp];
  const L1 = hypot(E0[0] - S[0], E0[1] - S[1]), L2 = hypot(W0[0] - E0[0], W0[1] - E0[1]);
  const r1 = atan2(E0[1] - S[1], E0[0] - S[0]), r2 = atan2(W0[1] - E0[1], W0[0] - E0[0]);
  const a1 = atan2(E[1] - S[1], E[0] - S[0]);
  const s1 = clamp(hypot(E[0] - S[0], E[1] - S[1]) / L1, 0.22, 1.12);
  const ex = S[0] + cos(a1) * L1 * s1, ey = S[1] + sin(a1) * L1 * s1;
  const a2 = atan2(W[1] - ey, W[0] - ex);
  const s2 = clamp(hypot(W[0] - ex, W[1] - ey) / L2, 0.3, 1.12);
  const up = wrap((a1 - r1) * R2D);
  const iu = IDX[upper], il = IDX[lower];
  c.p[iu] = up; c.p[iu + 4] = s1;
  c.p[il] = wrap((a2 - r2) * R2D - up); c.p[il + 4] = s2;
}

/** The per-frame scratch an action writes its pose into. */
export class Ctx {
  constructor() { this.p = newPose(); }
  begin(agent, piv, view, stance, T, t, dt, reduce) {
    this.agent = agent;
    this.id = agent.id;
    this.P = piv;
    this.view = view === 'left' || view === 'right' ? 'side' : view;
    this.side = this.view === 'side';
    this.back = this.view === 'back';
    this.front = this.view === 'front';
    this.seat = stance === 'sit';
    this.backSeat = this.back && this.seat;
    this.T = T + agent.phase;
    this.t = t;
    this.dt = dt;
    this.reduce = reduce;
    this.opts = agent.opts || {};
    this.p.set(REST);
    this.eyes = 'open';
    this.mouth = 'smile';
    this.top = null;
    this.drops = false;
    this.itemMode = '';
  }
  rot(part, v) { this.p[IDX[part]] += v; }
  off(part, dx, dy) { const i = IDX[part]; this.p[i + 1] += dx; this.p[i + 2] += dy; }
  scl(part, sx, sy) { const i = IDX[part]; this.p[i + 3] *= sx; this.p[i + 4] *= sy; }
  /** Arm 'L'/'R' by elbow and wrist targets in torso space. */
  aim(k, E, W) { aimBones(this, `arm${k}_upper`, `arm${k}_lower`, `shoulder${k}`, `elbow${k}`, `wrist${k}`, E, W); }
  /** Arm 'L'/'R' wrist to W by IK. bend +1: elbow on the clockwise side of the reach. */
  ik(k, W, bend) { twoBone(this, `arm${k}_upper`, `arm${k}_lower`, `shoulder${k}`, `elbow${k}`, `wrist${k}`, W, bend); }
  /** Leg 'L'/'R' ankle to A (side view, knee forward); the foot stays level plus `toe` degrees. */
  leg(k, A, toe = 0) {
    const abs = twoBone(this, `thigh${k}`, `shin${k}`, `hip${k}`, `knee${k}`, `ankle${k}`, A, 1);
    this.p[IDX[`foot${k}`]] = -abs - this.p[IDX.root] + toe;
  }
  /** A rest pose for one arm (hanging, a little life). */
  restArm(k, amt = 1) {
    const w = sin(this.T * 0.8 + (k === 'L' ? 0 : 1.7)) * amt;
    if (this.side) {
      this.rot(`arm${k}_upper`, k === 'L' ? -5 + w : 3 - w);
      this.rot(`arm${k}_lower`, -10);
    } else {
      const s = k === 'L' ? 1 : -1;
      this.rot(`arm${k}_upper`, s * (4 + w));
      this.rot(`arm${k}_lower`, -s * 5);
    }
  }
  /** Standing legs compressed (FB views: knees bend toward us) so the feet stay on the floor when the hips drop by `drop`. */
  plant(drop) {
    if (this.side) {
      for (const k of ['L', 'R']) {
        const H = this.P[`hip${k}`];
        this.leg(k, [H[0] + 3, H[1] + LEG - drop]);
      }
    } else {
      const f = (LEG - drop) / LEG;
      for (const k of ['L', 'R']) { this.scl(`thigh${k}`, 1, f); this.scl(`shin${k}`, 1, f); }
    }
  }
}

function breathe(c, amp = 0.9) { c.off('torso', 0, -amp * sin(c.T * 1.5)); }
function sway(c, k = 1) {
  c.rot('hairBack', 1.4 * k * sin(c.T * 0.9));
  c.rot('skirt', 0.7 * k * sin(c.T * 0.31 + 0.4));
}
/** Up on the toes by `h`. */
function tiptoe(c, h) {
  c.off('root', 0, -h);
  if (c.side) {
    for (const k of ['L', 'R']) {
      const H = c.P[`hip${k}`];
      c.leg(k, [H[0], H[1] + LEG + h], 40 * h / 8);
    }
  } else {
    const f = (LEG + h) / LEG;
    for (const k of ['L', 'R']) { c.scl(`thigh${k}`, 1, f); c.scl(`shin${k}`, 1, f); c.scl(`foot${k}`, 1, 1 - 0.035 * h); }
  }
}

// ---------------------------------------------------------------------------
// Seated at a desk, seen from behind: the approved style-frame art, whose arms
// rest on the keyboard. 'type' reproduces the style frame's idle motion.

function backSeat(c, mode) {
  const T = c.T, P = c.P;
  const breath = sin(T * 1.5);
  const tilt = c.id === 'joy' ? 2 : 0;
  c.off('torso', 0, -breath * 0.9);
  c.rot('torso', sin(T * 0.4) * 0.5);
  c.off('head', 0, breath * 0.3);
  if (mode === 'type' || mode === 'fast') {
    const fast = mode === 'fast';
    const k = fast ? 1.8 : 1, amp = fast ? 1.5 : 1;
    const typing = fast ? 1 : smooth((sin(T * 0.35 + c.agent.phase * 0.7) + 0.3) / 0.3);
    const tap = sin(T * 17 * k) * typing, tap2 = sin(T * 13 * k + 1.3) * typing;
    c.rot('head', sin(T * 0.46) * 2.2 + tilt);
    c.rot('armL_upper', tap2 * 1.2 * amp);
    c.rot('armR_upper', -tap * 0.8 * amp);
    c.rot('armL_lower', tap2 * 2.2 * amp);
    c.rot('armR_lower', fast ? tap * 3 : sin(T * 0.9) * 3 * typing);
    if (fast) { c.scl('torso', 1, 0.975); c.off('head', 0, 2); c.rot('head', 1.5 * sin(T * 5)); }
  } else if (mode === 'idle' || mode === 'read') {
    const read = mode === 'read';
    c.rot('head', (read ? 1.5 : 5) * sin(T * 0.27) + (read ? 0 : 2 * sin(T * 0.71)) + tilt);
    if (read) { c.off('head', 0, 3); c.aim('R', [52, -60], [44, -94]); c.aim('L', [-52, -60], [-44, -94]); }
    else { c.rot('armL_upper', 2); c.rot('armR_upper', -2); }
  } else if (mode === 'think') {
    // Hands laced behind the head, leaning back a little.
    const k = smooth(c.t / 0.7);
    c.aim('R', mixP(P.elbowR, [76, -166], k), mixP(P.wristR, [34, -194], k));
    c.aim('L', mixP(P.elbowL, [-76, -166], k), mixP(P.wristL, [-34, -194], k));
    c.scl('torso', 1, 1 + 0.015 * k);
    c.rot('head', 4 * sin(T * 0.3) + tilt);
  } else if (mode === 'sleep') {
    // Head down on folded arms; slow breathing.
    const k = smooth(c.t / 1.2);
    c.scl('torso', 1, 1 - 0.15 * k + 0.012 * sin(T * 1.1));
    c.off('head', 0, 12 * k);
    c.rot('head', (tilt + 7) * k);
    c.aim('R', mixP(P.elbowR, [56, -90], k), mixP(P.wristR, [16, -118], k));
    c.aim('L', mixP(P.elbowL, [-56, -90], k), mixP(P.wristL, [-16, -118], k));
  }
}

/** Seated on the sofa (front view) or, as a fallback, seen from the side. */
function seatFB(c, mode) {
  const T = c.T, t = c.t;
  breathe(c, 0.8);
  if (c.side) {
    c.rot('thighL', -86); c.rot('shinL', 86); c.rot('thighR', -92); c.rot('shinR', 92);
  }
  const lap = (k) => (c.side ? null : k === 'R' ? [[58, -56], [34, -10]] : [[-58, -56], [-34, -10]]);
  const onLap = (k, dy = 0) => {
    if (c.side) c.ik(k, [k === 'R' ? 46 : 40, -22 + dy], -1);
    else { const [E, W] = lap(k); c.aim(k, E, [W[0], W[1] + dy]); }
  };
  if (mode === 'type' || mode === 'fast') {
    const f = mode === 'fast' ? 1.8 : 1;
    onLap('R', 2 * sin(T * 17 * f)); onLap('L', 2 * sin(T * 13 * f + 1.3));
    c.off('head', 0, 2); c.rot('head', 1.5 * sin(T * 0.4));
  } else if (mode === 'think') {
    if (c.side) { c.ik('R', [42, -138], -1); onLap('L'); c.rot('head', -4); }
    else { c.aim('R', [44, -74], [16, -132]); onLap('L'); c.rot('head', -5 + 2 * sin(T * 0.5)); }
    c.mouth = sin(T * 0.4) > 0.5 ? 'o' : 'smile';
  } else if (mode === 'sleep') {
    onLap('R'); onLap('L');
    c.rot('head', c.side ? 14 : 11 + 1.5 * sin(T * 0.6)); c.off('head', 0, 5);
    c.rot('torso', c.side ? 3 : 2);
    c.scl('torso', 1, 1 + 0.01 * sin(T * 1.1));
    c.eyes = 'closed'; c.mouth = 'o';
  } else if (mode === 'read') {
    c.itemMode = 'read';
    const turn = env(t, 7, 0.82, 0.88, 0.9, 0.97);
    if (c.side) { c.ik('R', [44, -80], -1); c.ik('L', mixP([40, -76], [50, -88], turn), -1); c.rot('head', 9); }
    else {
      c.aim('R', [56, -54], [26, -84]);
      c.aim('L', mixP([-56, -54], [-30, -70], turn), mixP([-26, -84], [14, -92], turn));
      c.off('head', 0, 3); c.rot('head', 1.5 * sin(T * 0.33));
    }
  } else {
    onLap('R'); onLap('L');
    c.rot('head', 4 * sin(T * 0.27) + 2 * sin(T * 0.71));
  }
  sway(c, 0.6);
}

// ---------------------------------------------------------------------------
// Actions. Each writes a full pose for "now"; agents.js blends between them.

export const ACTIONS = {
  'stand-idle'(c) {
    breathe(c);
    const T = c.T;
    c.rot('root', 0.6 * sin(T * 0.31));
    c.rot('head', 3.5 * (sin(T * 0.23) + 0.5 * sin(T * 0.71 + 1)));
    c.off('torso', 1.2 * sin(T * 0.31), 0);
    c.restArm('L'); c.restArm('R');
    sway(c);
  },

  walk(c) {
    const ag = c.agent;
    const v = max(20, +c.opts.speed || ag.walkSpeed);
    const r = v / WALK_SPEED;
    const D = STEP * Math.pow(r, 0.5);
    if (!c.reduce) {
      // Advance by the distance the origin really moved (behavior may ease
      // or cap), or by the speed when it did not move (the pose sheet).
      const dist = ag._moved > 0.01 ? min(ag._moved, v * c.dt * 3 + 2) : v * c.dt;
      ag.walkPhase = (ag.walkPhase + dist / (2 * D)) % 1;
    }
    const ph = ag.walkPhase;
    const hurry = clamp(r - 1, 0, 1);
    const half = D / 2;
    const low = LEG - Math.sqrt(LEG * LEG - half * half) + 1.5;
    const bob = low * (0.5 + 0.5 * cos(ph * 2 * TAU)) + 4 * hurry;
    const b2 = sin(ph * 2 * TAU);
    c.off('root', 0, bob);
    const sw = cos(ph * TAU); // +1: right leg forward, right arm back
    if (c.side) {
      for (const [k, o] of [['R', 0], ['L', 0.5]]) {
        const p = (ph + o) % 1;
        const H = c.P[`hip${k}`];
        let fx, lift = 0, toe = 0;
        if (p < 0.5) {
          const u = p / 0.5;
          fx = half - D * u; // planted: slides back exactly as fast as the body moves
          toe = -10 * (1 - smooth(u / 0.15));
        } else {
          const u = (p - 0.5) / 0.5;
          fx = -half + D * smooth(u);
          lift = sin(PI * u) * (12 + 10 * hurry);
          toe = 28 * (1 - smooth(u * 2.4)) - 10 * smooth((u - 0.6) / 0.4);
        }
        c.leg(k, [H[0] + fx, H[1] + LEG - bob - lift], toe);
      }
      const A1 = 16 + 18 * hurry;
      c.rot('armR_upper', A1 * sw);
      c.rot('armL_upper', -A1 * sw);
      c.rot('armR_lower', -10 - 16 * max(0, -sw) - 55 * hurry);
      c.rot('armL_lower', -10 - 16 * max(0, sw) - 55 * hurry);
      c.rot('torso', 2 + 6 * hurry);
      c.rot('head', -1 - 3 * hurry + 1.3 * sin(ph * 2 * TAU - 0.8));
      c.rot('hairBack', 5 + 8 * hurry + 3 * sin(ph * 2 * TAU - 1.4));
      c.rot('skirt', 2 * sin(ph * 2 * TAU - 1));
      c.scl('skirt', 1 + 0.04 * abs(sw), 1);
    } else {
      const f = (LEG - bob) / LEG;
      for (const [k, o] of [['R', 0], ['L', 0.5]]) {
        const p = (ph + o) % 1;
        const lift = p < 0.5 ? 0 : sin(PI * (p - 0.5) / 0.5);
        const fl = f - (0.13 + 0.06 * hurry) * lift;
        c.scl(`thigh${k}`, 1, fl);
        c.scl(`shin${k}`, 1, fl);
        c.scl(`foot${k}`, 1, 1 - 0.25 * lift);
      }
      for (const [k, s, sg] of [['R', sw, -1], ['L', -sw, 1]]) {
        // s > 0: this arm swings back (away from a front-view camera).
        const fwd = max(0, -s);
        c.rot(`arm${k}_upper`, sg * (5 + 3 * hurry) + sg * 3 * s);
        c.scl(`arm${k}_upper`, 1, 1 - 0.1 * fwd - 0.05 * abs(s));
        c.rot(`arm${k}_lower`, -sg * (6 + 30 * hurry) * (0.4 + fwd));
        c.scl(`arm${k}_lower`, 1, 1 - 0.15 * fwd);
      }
      c.rot('torso', 1.4 * sin(ph * TAU));
      c.rot('head', -1.4 * sin(ph * TAU) + 0.8 * b2);
      c.rot('hairBack', 2 * sin(ph * TAU - 0.9));
      c.scl('skirt', 1 + 0.035 * abs(b2), 1);
    }
  },

  'look-out'(c) {
    breathe(c);
    const T = c.T;
    c.rot('root', 0.5 * sin(T * 0.27));
    if (c.side) {
      c.ik('L', [-30, -14], -1); c.ik('R', [-24, -12], -1);
      c.rot('head', -4 + 2 * sin(T * 0.2));
    } else {
      // Hands clasped behind the back (in front, seen from the front).
      c.aim('R', [58, -58], [8, -16]);
      c.aim('L', [-58, -58], [-8, -16]);
      if (c.back) c.top = ['armL_lower', 'armR_lower', 'item'];
      c.rot('head', 3 * sin(T * 0.21));
      c.off('head', 0, c.back ? 1.5 : -1);
    }
    sway(c);
  },

  'use-counter'(c) {
    breathe(c, 0.6);
    const T = c.T;
    const work = env(c.t, 4.2, 0.05, 0.15, 0.6, 0.7);
    const sx = 6 * cos(T * 6) * work, sy = 3 * sin(T * 6) * work;
    if (c.side) {
      c.ik('R', [46 + sx, -78 + sy], -1); c.ik('L', [40, -74], -1);
      c.rot('head', 7); c.rot('torso', 3);
    } else {
      c.aim('R', [60, -62], [26 + sx, -84 + sy]);
      c.aim('L', [-60, -62], [-26, -82 + 2 * sin(T * 1.3)]);
      c.rot('head', 2 * sin(T * 0.5)); c.off('head', 0, 3);
    }
    sway(c, 0.6);
  },

  'reach-low'(c) {
    const T = c.T;
    const k = env(c.t, 6, 0.04, 0.2, 0.74, 0.9);
    breathe(c, 0.5);
    const crouch = 24 * k;
    c.off('root', 0, crouch);
    c.plant(crouch);
    const rum = 4 * sin(T * 4.3) * k;
    if (c.side) {
      c.rot('torso', 24 * k);
      c.ik('R', mixP([6, 0], [62 + rum, -10], k), -1);
      c.ik('L', mixP([0, 0], [30, -20], k), -1);
      c.rot('head', -12 * k);
    } else {
      c.scl('torso', 1, 1 - 0.1 * k);
      c.aim('R', mixP([56, -58], [62, -46], k), mixP([58, -4], [40 + rum, -24], k));
      c.aim('L', mixP([-56, -58], [-62, -50], k), mixP([-58, -4], [-46, 8], k));
      c.off('head', 0, 4 * k);
    }
    sway(c, 1 + k);
  },

  'reach-high'(c) {
    const T = c.T;
    const k = env(c.t, 5.5, 0.04, 0.24, 0.7, 0.88);
    const look = 5 * sin(T * 3.1) * k;
    breathe(c, 0.6);
    tiptoe(c, 7 * k);
    if (c.side) {
      c.ik('R', mixP([6, 0], [70 + look, -202], k), -1);
      c.restArm('L');
      c.rot('head', -10 * k);
    } else {
      c.aim('R', mixP([56, -58], [72, -168], k), mixP([58, -4], [66 + look, -226], k));
      c.restArm('L');
      c.rot('torso', 3 * k); c.scl('torso', 1, 1 + 0.02 * k);
      c.off('head', 0, (c.back ? 2 : -2) * k);
    }
    sway(c);
  },

  water(c) {
    breathe(c, 0.6);
    const T = c.T;
    const pour = env(c.t, 4, 0.04, 0.16, 0.7, 0.82);
    c.itemMode = 'pour';
    if (c.side) {
      c.ik('R', [42, -66 + 6 * pour], -1);
      c.restArm('L');
      c.rot('torso', 4); c.rot('head', 8 * pour);
    } else {
      c.aim('R', [68, -74], [80, -66 + 4 * pour]);
      c.restArm('L');
      c.rot('head', 4 * pour); c.rot('torso', 1.5 * pour);
    }
    c.rot('item', 40 * pour + 3 * sin(T * 2.2) * pour);
    c.drops = pour > 0.55;
    sway(c);
  },

  drink(c) {
    breathe(c, 0.7);
    const sip = env(c.t, 5.2, 0.05, 0.17, 0.42, 0.54);
    if (c.side) {
      c.ik('R', mixP([38, -70], [52, -146], sip), -1);
      c.restArm('L');
      c.rot('head', -7 * sip);
      c.rot('item', -50 * sip);
    } else {
      c.aim('R', mixP([60, -58], [40, -96], sip), mixP([34, -72], [8, -138], sip));
      c.restArm('L');
      c.off('head', 0, (c.back ? 2 : -2) * sip);
      c.rot('item', -40 * sip);
    }
    if (sip > 0.6) c.eyes = 'closed';
    sway(c);
  },

  stretch(c) {
    const T = c.T;
    const k = env(c.t, 5, 0.04, 0.22, 0.72, 0.9);
    const lean = sin(c.t * 1.4) * k;
    tiptoe(c, 5 * k);
    if (c.side) {
      // Arms up and a little back, so the near one passes behind the face.
      c.ik('R', mixP([6, 0], [-18, -228], k), -1);
      c.ik('L', mixP([0, 0], [-26, -224], k), -1);
      c.rot('torso', -5 * k); c.rot('head', -9 * k);
    } else {
      c.aim('R', mixP([56, -58], [68, -166], k), mixP([58, -4], [62, -224], k));
      c.aim('L', mixP([-56, -58], [-68, -166], k), mixP([-58, -4], [-62, -224], k));
      c.rot('torso', 6 * lean); c.rot('head', 4 * lean);
    }
    c.scl('torso', 1, 1 + 0.03 * k);
    if (k > 0.5) { c.eyes = 'happy'; c.mouth = 'o'; }
    sway(c, 1.5);
  },

  wave(c) {
    breathe(c);
    const t = c.t;
    const k = smooth(t / 0.4);
    const w = sin(t * 11) * 16 * k;
    if (c.side) c.ik('R', mixP([6, 0], [72, -186], k), -1);
    else c.aim('R', mixP([56, -58], [84, -148], k), mixP([58, -4], [88, -206], k));
    c.rot('armR_lower', w);
    c.restArm('L');
    c.rot('head', 4 * k);
    c.mouth = 'open';
    if (sin(t * 0.9) > 0.55) c.eyes = 'happy';
    sway(c);
  },

  talk(c) {
    breathe(c);
    const t = c.t;
    const speaking = sin(t * 1.9) > -0.35;
    c.mouth = speaking && sin(t * 17) > -0.1 ? 'open' : 'smile';
    const gx = 8 * sin(t * 2.3) + 4 * sin(t * 3.7), gy = 6 * sin(t * 3.1);
    if (c.side) c.ik('R', [30 + 0.6 * gx, -92 + gy], -1);
    else c.aim('R', [62, -62], [46 + gx, -82 + gy]);
    c.restArm('L');
    c.rot('head', 3 * sin(t * 2.1));
    c.off('head', 0, 1.2 * sin(t * 4.2));
    if (sin(t * 0.7) > 0.8) c.eyes = 'happy';
    sway(c);
  },

  'sit-idle'(c) { if (c.backSeat) backSeat(c, 'idle'); else seatFB(c, 'idle'); },
  'sit-type'(c) { if (c.backSeat) backSeat(c, 'type'); else seatFB(c, 'type'); },
  'sit-type-fast'(c) { if (c.backSeat) backSeat(c, 'fast'); else seatFB(c, 'fast'); },
  'sit-think'(c) { if (c.backSeat) backSeat(c, 'think'); else seatFB(c, 'think'); },
  'sleep-desk'(c) { if (c.backSeat) backSeat(c, 'sleep'); else seatFB(c, 'sleep'); c.eyes = 'closed'; },
  'sit-read'(c) { if (c.backSeat) backSeat(c, 'read'); else seatFB(c, 'read'); },
  /** A sip while seated (agents.js plays it for 'drink' when the agent is sitting). */
  'sit-drink'(c) {
    const sip = env(c.t, 5.2, 0.05, 0.17, 0.42, 0.54);
    if (c.backSeat) {
      backSeat(c, 'idle');
      c.aim('R', mixP(c.P.elbowR, [66, -96], sip), mixP(c.P.wristR, [30, -150], sip));
      c.off('head', 0, 2 * sip);
    } else {
      seatFB(c, 'idle');
      if (c.side) c.ik('R', mixP([40, -40], [52, -146], sip), -1);
      else c.aim('R', mixP([58, -56], [40, -96], sip), mixP([34, -40], [8, -138], sip));
      c.rot('item', -45 * sip);
    }
    if (sip > 0.6) c.eyes = 'closed';
  },
};
