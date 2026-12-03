// roster.js — who works in the office: Spanish labels for the UI, accent
// colours, Telegram handles, and which desk is theirs. Keyed by agent id.
// Vacant desks are kept for agents that do not exist yet; when one is built
// it takes over its desk (and live.js will learn it from ymir.services.json).

export const ROSTER = {
  erwin: {
    id: 'erwin',
    name: 'Erwin',
    role: 'Contador',
    accent: '#3f7d5a',
    telegram: 'erwin_household_bot',
    desk: 'desk.erwin',
  },
  joy: {
    id: 'joy',
    name: 'Joy',
    role: 'Secretaria',
    accent: '#f08a6c',
    telegram: 'joy_household_bot',
    desk: 'desk.joy',
  },
  ymir: {
    id: 'ymir',
    name: 'Ymir',
    role: 'Administradora',
    accent: '#7fb8e0',
    telegram: 'ymir_household_bot',
    desk: 'desk.ymir',
  },
  inventory: {
    id: 'inventory',
    name: null,
    role: 'Inventario',
    division: 'Inventario del hogar',
    vacant: true,
    label: 'Reservado',
    desk: 'desk.vacant1',
  },
  health: {
    id: 'health',
    name: null,
    role: 'Salud',
    division: 'Salud',
    vacant: true,
    label: 'Reservado',
    desk: 'desk.vacant2',
  },
};

/** Agents that exist today, left to right on the desk row. */
export const AGENT_IDS = ['erwin', 'joy', 'ymir'];

/** Desks kept for agents still to come. */
export const VACANT_IDS = ['inventory', 'health'];

/** Activity labels for the UI (live state, chunk 2 onward). */
export const ACTIVITY_LABEL = {
  working: 'Trabajando',
  done: 'Listo',
  idle: 'Disponible',
  sleeping: 'Descansando',
  away: 'Fuera',
  vacant: 'Reservado',
};

export const telegramUrl = (handle) => `https://t.me/${handle}`;

/** Helper services of each agent, as the card shows them (ids from ymir.services.json). */
export const HELPER_LABEL = {
  'erwin-announce': 'Avisos en Finanzas',
  'joy-watch': 'Vigilancia del correo',
  'joy-remind': 'Recordatorios',
  'ymir-watch': 'Vigilancia de servicios',
};

/** Service state words for the card: [label, tone] with tone ok | wait | bad | off. */
export const SERVICE_STATE = {
  running: ['funcionando', 'ok'],
  waiting: ['en espera', 'wait'],
  blocked: ['bloqueado', 'bad'],
  failed: ['con fallo', 'bad'],
  stopped: ['detenido', 'off'],
  disabled: ['desactivado', 'off'],
  unknown: ['sin datos', 'off'],
};

/** What an agent is doing around the office (behavior.js step -> Spanish). */
export const ROUTINE_LABEL = {
  coffee: 'Tomando café',
  fridge: 'Buscando algo en la nevera',
  bookshelf: 'Mirando la biblioteca',
  sofa: 'Leyendo en el sofá',
  door: 'Saliendo un momento',
  drink: 'Tomando café',
  'sit-read': 'Leyendo en el sofá',
};
