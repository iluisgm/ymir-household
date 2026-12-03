// time.js — Santo Domingo's clock -> phase of the day -> palette.
//
// Phases: dawn, day, golden, dusk, night, blended smoothly between keyframe
// hours. `?hora=21` (decimals allowed: `?hora=17.5`) forces the hour for
// previews. Santo Domingo is UTC-4 all year (no daylight saving).

import { VP, SEA_Y, GLASS, PPM, CAMERA } from './world.js';

export const ZONE = 'America/Santo_Domingo';

export const PHASES = ['dawn', 'day', 'golden', 'dusk', 'night'];

/** Spanish names for the UI. */
export const PHASE_LABEL = {
  dawn: 'Amanecer',
  day: 'Día',
  golden: 'Hora dorada',
  dusk: 'Atardecer',
  night: 'Noche',
};

// Keyframes: [hour, phase]. Between two keys the palette eases from one to
// the next; equal neighbours make a plateau (17.15-17.85 is pure golden).
const KEYS = [
  [0, 'night'], [4.9, 'night'], [5.9, 'dawn'], [7.3, 'day'], [16.1, 'day'],
  [17.15, 'golden'], [17.85, 'golden'], [18.45, 'dusk'], [19.3, 'night'], [24, 'night'],
];

const SUNRISE = 6.4;
const SUNSET = 18.05;

// ---------------------------------------------------------------------------
// The clock

/** The hour forced with ?hora=, or null. */
export function forcedHour() {
  const raw = new URLSearchParams(location.search).get('hora');
  if (raw == null || raw === '') return null;
  const h = parseFloat(raw.replace(',', '.'));
  return Number.isFinite(h) ? ((h % 24) + 24) % 24 : null;
}

const clockFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: ZONE, hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

/** Decimal hour in Santo Domingo now (or the forced one). */
export function currentHour(now = new Date()) {
  const forced = forcedHour();
  if (forced != null) return forced;
  const parts = Object.fromEntries(clockFmt.formatToParts(now).map((p) => [p.type, p.value]));
  return (+parts.hour % 24) + (+parts.minute) / 60 + (+parts.second) / 3600;
}

/** "11:05 a. m." in the es-DO style. */
export function formatClock(hour) {
  let h = Math.floor(hour);
  let m = Math.floor((hour - h) * 60 + 1e-6);
  if (m === 60) { m = 0; h = (h + 1) % 24; }
  const suffix = h < 12 ? 'a. m.' : 'p. m.';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${suffix}`;
}

// ---------------------------------------------------------------------------
// Colour helpers (mixing in OKLab so blends stay clean, never muddy)

export function hexToRgb(hex) {
  const h = hex.replace('#', '');
  const n = parseInt(h.length === 3 ? h.replace(/./g, '$&$&') : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex([r, g, b]) {
  const c = (v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0');
  return `#${c(r)}${c(g)}${c(b)}`;
}

const toLin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const toSrgb = (c) => 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);

function rgbToOklab([r, g, b]) {
  r = toLin(r); g = toLin(g); b = toLin(b);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

function oklabToRgb([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    toSrgb(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    toSrgb(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    toSrgb(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
  ];
}

/** Mix two hex colours, t in [0, 1]. */
export function mix(a, b, t) {
  if (t <= 0) return a;
  if (t >= 1) return b;
  const A = rgbToOklab(hexToRgb(a));
  const B = rgbToOklab(hexToRgb(b));
  return rgbToHex(oklabToRgb(A.map((v, i) => v + (B[i] - v) * t)));
}

/** Hex + alpha -> rgba() string. */
export function rgba(hex, a) {
  const [r, g, b] = hexToRgb(hex);
  return `rgba(${r},${g},${b},${+a.toFixed(3)})`;
}

// ---------------------------------------------------------------------------
// Palettes. Keys are shared by every phase; strings are colours, numbers are
// strengths in [0, 1], arrays are interior tint multipliers.

const PALETTES = {
  day: {
    skyTop: '#0a74c4', skyMid: '#4fb0e6', skyLow: '#bfe0f5', haze: '#e6f3fb',
    cloudLit: '#f6f8fd', cloudRim: '#ffffff', cloudShade: '#c9d6ea', cloudBase: '#9fb2cf', cloudDeep: '#aeb5da',
    sun: '#fffbea', sunGlow: '#fff4cf',
    seaFar: '#0f6fa8', seaMid: '#1fa3e6', seaNear: '#46c4e0', seaLine: '#8fd8f2', glint: '#ffffff',
    mountain: '#8db8d2', hillFar: '#6fa98e', hillLight: '#9fd36b', hillMid: '#4f9a55', hillShadow: '#2c5a3c',
    townWall: '#f4ede0', townWall2: '#e9d6b8', townShade: '#bdb9cf', roofA: '#c8553d', roofB: '#3f6e8c',
    roofShade: '#8f3f3a', windowDay: '#5a7894', windowLit: '#ffcf6e',
    viaduct: '#ece5d8', viaductShade: '#aaa6bd', beach: '#f3e4c2', foam: '#ffffff',
    trunk: '#8a6a4a', bird: '#3a3440',
    stars: 0, moon: 0, litWindows: 0.02, glints: 0.9, lighthouse: 0,
    tint: [1, 1, 1], sat: 1, glass: 'rgba(190,225,245,0.10)', glare: 1,
    shafts: 0.55, shaftColor: '#fff2c9', lamps: 0, screens: 0.25, rim: 0, steam: 0.85,
  },
  golden: {
    skyTop: '#4a8fc2', skyMid: '#f2bf86', skyLow: '#fbdca2', haze: '#ffe6b4',
    cloudLit: '#ffeacb', cloudRim: '#fff6dc', cloudShade: '#e0b0ae', cloudBase: '#a1879f', cloudDeep: '#c99aab',
    sun: '#fff6d2', sunGlow: '#ffd27e',
    seaFar: '#3a7aa3', seaMid: '#5d9ec2', seaNear: '#86bccc', seaLine: '#f6d9a2', glint: '#ffe7a6',
    mountain: '#b9a7ad', hillFar: '#9f9c7f', hillLight: '#c9cb63', hillMid: '#6f8f4b', hillShadow: '#3d4b3b',
    townWall: '#fde7c8', townWall2: '#f2cfa2', townShade: '#c9a6a4', roofA: '#d4613f', roofB: '#4f6f88',
    roofShade: '#9a4a45', windowDay: '#7b6f88', windowLit: '#ffcf6e',
    viaduct: '#f6dfc2', viaductShade: '#b79ca6', beach: '#f7ddad', foam: '#fff1d2',
    trunk: '#7c5a40', bird: '#4a3a40',
    stars: 0, moon: 0, litWindows: 0.12, glints: 1, lighthouse: 0,
    tint: [1.0, 0.88, 0.7], sat: 1.12, glass: 'rgba(255,210,150,0.10)', glare: 0.8,
    shafts: 0.9, shaftColor: '#ffeab4', lamps: 0.25, screens: 0.4, rim: 0.2, steam: 0.85,
  },
  dusk: {
    skyTop: '#2c3a78', skyMid: '#b56f96', skyLow: '#f4a57c', haze: '#eaa98c',
    cloudLit: '#f5b6a1', cloudRim: '#ffd5ab', cloudShade: '#7e6898', cloudBase: '#4f4b7e', cloudDeep: '#66598c',
    sun: '#ffe1b0', sunGlow: '#ff9f70',
    seaFar: '#33406e', seaMid: '#4c5b8c', seaNear: '#5d6c98', seaLine: '#f0a98a', glint: '#ffc79e',
    mountain: '#6d6491', hillFar: '#5a607f', hillLight: '#5f6d6b', hillMid: '#3e5056', hillShadow: '#27343e',
    townWall: '#cbb6c3', townWall2: '#b6a0b4', townShade: '#7e7197', roofA: '#9b4d56', roofB: '#404f71',
    roofShade: '#6b3a4c', windowDay: '#4c4a6b', windowLit: '#ffcf6e',
    viaduct: '#bba7b9', viaductShade: '#706889', beach: '#c8abb1', foam: '#f3c9c0',
    trunk: '#4c3d45', bird: '#2b2738',
    stars: 0.3, moon: 0.35, litWindows: 0.62, glints: 0.7, lighthouse: 0.5,
    tint: [0.66, 0.6, 0.8], sat: 0.84, glass: 'rgba(120,100,170,0.12)', glare: 0.5,
    shafts: 0.12, shaftColor: '#ffb38a', lamps: 0.75, screens: 0.75, rim: 0.6, steam: 0.6,
  },
  night: {
    skyTop: '#141a3a', skyMid: '#2a3566', skyLow: '#5a5f8e', haze: '#4d5482',
    cloudLit: '#5e6694', cloudRim: '#9ea7da', cloudShade: '#3a4170', cloudBase: '#2b3160', cloudDeep: '#333a69',
    sun: '#fff0c8', sunGlow: '#ff9f70',
    seaFar: '#1a2550', seaMid: '#1d2a58', seaNear: '#233163', seaLine: '#3d4a80', glint: '#f6c768',
    mountain: '#29315a', hillFar: '#252d50', hillLight: '#2b4a45', hillMid: '#1f3a3b', hillShadow: '#1b2e33',
    townWall: '#4a5074', townWall2: '#42476b', townShade: '#32375b', roofA: '#5b3b50', roofB: '#293758',
    roofShade: '#3a2840', windowDay: '#2c3253', windowLit: '#ffcf6e',
    viaduct: '#4e5478', viaductShade: '#30355a', beach: '#3d4268', foam: '#6a74a6',
    trunk: '#2a2a3c', bird: '#1a1a2a',
    stars: 1, moon: 1, litWindows: 1, glints: 0.8, lighthouse: 1,
    tint: [0.22, 0.27, 0.5], sat: 0.7, glass: 'rgba(40,55,110,0.18)', glare: 0.22,
    shafts: 0, shaftColor: '#ffd27a', lamps: 1, screens: 1, rim: 1, steam: 0.45,
  },
  dawn: {
    skyTop: '#4d6cab', skyMid: '#e8a7b5', skyLow: '#ffd9b0', haze: '#f8cfba',
    cloudLit: '#ffe4d8', cloudRim: '#fff2e4', cloudShade: '#b8a3c9', cloudBase: '#8a82ae', cloudDeep: '#a596c0',
    sun: '#fff1d8', sunGlow: '#ffc3a0',
    seaFar: '#4b699d', seaMid: '#7c8fbc', seaNear: '#94a6c9', seaLine: '#f2c7bd', glint: '#ffe2c6',
    mountain: '#9a95b9', hillFar: '#8a91a7', hillLight: '#9db37b', hillMid: '#5e7e63', hillShadow: '#39514b',
    townWall: '#f0ddd7', townWall2: '#ddc5c3', townShade: '#a698b6', roofA: '#ba614f', roofB: '#4e6686',
    roofShade: '#874a4c', windowDay: '#6d6b8b', windowLit: '#ffcf6e',
    viaduct: '#e4d2ce', viaductShade: '#9e93af', beach: '#e9d0c1', foam: '#fff0ea',
    trunk: '#6a5250', bird: '#3a3440',
    stars: 0.15, moon: 0.2, litWindows: 0.35, glints: 0.8, lighthouse: 0.3,
    tint: [0.9, 0.85, 0.93], sat: 0.93, glass: 'rgba(220,190,220,0.10)', glare: 0.6,
    shafts: 0.3, shaftColor: '#ffd6b8', lamps: 0.35, screens: 0.5, rim: 0.3, steam: 0.85,
  },
};

const smooth = (t) => t * t * (3 - 2 * t);

/** Weight of each phase at an hour (they add up to 1). */
export function weightsAt(hour) {
  const w = { dawn: 0, day: 0, golden: 0, dusk: 0, night: 0 };
  for (let i = 0; i < KEYS.length - 1; i++) {
    const [h0, p0] = KEYS[i];
    const [h1, p1] = KEYS[i + 1];
    if (hour >= h0 && hour <= h1) {
      const t = h1 === h0 ? 0 : smooth((hour - h0) / (h1 - h0));
      w[p0] += 1 - t;
      w[p1] += t;
      return w;
    }
  }
  w.night = 1;
  return w;
}

/** Blend the palettes by weight. Colours mix in OKLab, numbers linearly. */
export function paletteAt(weights) {
  const names = PHASES.filter((p) => weights[p] > 1e-4);
  const out = {};
  for (const key of Object.keys(PALETTES.day)) {
    const first = PALETTES[names[0]][key];
    if (typeof first === 'number') {
      out[key] = names.reduce((acc, p) => acc + PALETTES[p][key] * weights[p], 0);
    } else if (Array.isArray(first)) {
      out[key] = first.map((_, i) => names.reduce((acc, p) => acc + PALETTES[p][key][i] * weights[p], 0));
    } else if (key === 'glass') {
      out[key] = PALETTES[names.reduce((a, p) => (weights[p] > weights[a] ? p : a), names[0])][key];
    } else {
      // Progressive OKLab mix across however many phases are active.
      let acc = first;
      let total = weights[names[0]];
      for (let i = 1; i < names.length; i++) {
        const wi = weights[names[i]];
        total += wi;
        acc = mix(acc, PALETTES[names[i]][key], wi / total);
      }
      out[key] = acc;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Sun and moon. The glass faces the sea to the west-south-west, so the sun
// crosses the view only late in the day and sets over the water on the right.

const PX_PER_TAN = PPM * CAMERA.dist; // world px per unit of tangent seen through the glass

export function sunAt(hour) {
  const dayT = (hour - SUNRISE) / (SUNSET - SUNRISE);
  const elev = 58 * Math.sin(Math.PI * Math.max(-0.15, Math.min(1.15, dayT))); // degrees
  const az = (hour - 15.2) * 6.2; // degrees right of the glass normal
  // Stylised placement in the view: the elevation is compressed so the
  // golden-hour sun hangs over the sea instead of hiding behind the ceiling.
  // By day the real sun would be above the glass; it is kept in the band
  // above the transom, sliding from the upper left as the day goes on.
  const x = Math.max(GLASS.x0 + 150, VP.x + Math.tan((az * Math.PI) / 180) * PX_PER_TAN);
  const y = Math.max(GLASS.y0 + 55, SEA_Y - 14 - elev * 11);
  const up = elev > -4;
  return { elev, az, x, y, up, visible: up };
}

export function moonAt(hour) {
  // A slow arc over the left half of the view during the night.
  const t = ((hour - 18 + 24) % 24) / 12; // 0 at 18h, 1 at 6h
  return { x: GLASS.x0 + 1640 + t * 520, y: 440 - Math.sin(Math.PI * Math.min(1, Math.max(0, t))) * 110 };
}

/** Everything the scene needs for one moment. */
export function stateAt(hour) {
  const weights = weightsAt(hour);
  const palette = paletteAt(weights);
  const phase = PHASES.reduce((a, p) => (weights[p] > weights[a] ? p : a), 'day');
  const night = Math.min(1, weights.night + weights.dusk * 0.7 + weights.dawn * 0.4);
  return { hour, weights, phase, palette, night, sun: sunAt(hour), moon: moonAt(hour) };
}
