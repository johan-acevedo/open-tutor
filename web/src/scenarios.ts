import type { BandId } from './bands';
import type { Profile } from './db';
import type { BoardItem, Note } from './protocol';
import type { Pill, Pose } from './avatarState';
import { divisionBody, klockanBody } from 'virtual:screen-demo';
import { sv } from './locales/sv';
import stepMeta from './scenarioSteps.json';

export type ScenarioStepId =
  | '01-landing-first'
  | '02-landing-returning'
  | '03-call-greeting'
  | '04-call-smart-screen'
  | '05-call-homework-tray'
  | '06-call-quiet-work'
  | '07-session-end';

type StepMeta = {
  id: ScenarioStepId;
  title: string;
  description: string;
  band: BandId;
  phase: 'profiles' | 'live' | 'ended';
};

export type ScenarioStep = StepMeta & {
  /** Profiles present in the browser for landing steps. */
  profiles: Profile[];
  /** Active learner profile for live / ended steps. */
  learner: Profile;
  /** Live call state. */
  items: BoardItem[];
  activeItemId: string | null;
  pose: Pose;
  pill: Pill | null;
  caption: string;
  /** Whether the HomeworkTray overlay is open with a sample math photo. */
  homeworkTray: boolean;
  /** Initial phone view when an item is on the board. */
  phoneView: 'fox' | 'item';
  /** Notes shown on the session end card. */
  sessionNotes: Note[];
};

export const SCENARIO_ID = 'math-homework';

const PREVIOUS_NOTES: Note[] = [
  {
    at: '2026-12-08T16:15:00Z',
    topic: sv['scenario.note1Topic'],
    clicked: sv['scenario.note1Clicked'],
    tricky: sv['scenario.note1Tricky'],
    next: sv['scenario.note1Next'],
  },
  {
    at: '2026-12-10T17:05:00Z',
    topic: sv['scenario.note2Topic'],
    clicked: sv['scenario.note2Clicked'],
    tricky: sv['scenario.note2Tricky'],
    next: sv['scenario.note2Next'],
  },
];

const SESSION_NOTES: Note[] = [
  {
    at: '2026-12-11T16:40:00Z',
    topic: sv['scenario.sessionTopic'],
    clicked: sv['scenario.sessionClicked'],
    tricky: sv['scenario.sessionTricky'],
    next: sv['scenario.sessionNext'],
  },
];

/** Fictional test learner — never real user data. */
export const SCENARIO_LEARNER: Profile = {
  id: 'scenario-noa',
  name: 'Noa',
  grade: 5,
  band: 'primary',
  notes: PREVIOUS_NOTES,
  createdAt: 1733500000000,
};

const KLOCKAN_ITEM: BoardItem = {
  id: 'scenario-klockan',
  kind: 'page',
  title: sv['demo.klockanTitle'],
  body: klockanBody,
};

const DIVISION_ITEM: BoardItem = {
  id: 'scenario-division',
  kind: 'page',
  title: sv['demo.divisionTitle'],
  body: divisionBody,
};

const SPEAKING_PILL: Pill = {
  label: sv['pill.speaking'],
  icon: 'bars',
  tone: 'cyan',
  animateBars: true,
};

const LISTENING_PILL: Pill = {
  label: sv['pill.listening'],
  icon: 'ear',
  tone: 'cyan',
  animateBars: false,
};

const WAITING_PILL: Pill = {
  label: sv['pill.waiting'],
  icon: 'circle',
  tone: 'grey',
  animateBars: false,
};

const STEP_STATES: Record<ScenarioStepId, Omit<ScenarioStep, keyof StepMeta>> = {
  '01-landing-first': {
    profiles: [],
    learner: SCENARIO_LEARNER,
    items: [],
    activeItemId: null,
    pose: 'greeting',
    pill: null,
    caption: '',
    homeworkTray: false,
    phoneView: 'fox',
    sessionNotes: [],
  },
  '02-landing-returning': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [],
    activeItemId: null,
    pose: 'greeting',
    pill: null,
    caption: '',
    homeworkTray: false,
    phoneView: 'fox',
    sessionNotes: [],
  },
  '03-call-greeting': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [],
    activeItemId: null,
    pose: 'greeting',
    pill: SPEAKING_PILL,
    caption: sv['scenario.captionGreeting'],
    homeworkTray: false,
    phoneView: 'fox',
    sessionNotes: [],
  },
  '04-call-smart-screen': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [KLOCKAN_ITEM],
    activeItemId: KLOCKAN_ITEM.id,
    pose: 'pointing',
    pill: SPEAKING_PILL,
    caption: sv['scenario.captionSmartScreen'],
    homeworkTray: false,
    phoneView: 'item',
    sessionNotes: [],
  },
  '05-call-homework-tray': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [KLOCKAN_ITEM],
    activeItemId: KLOCKAN_ITEM.id,
    pose: 'listening',
    pill: LISTENING_PILL,
    caption: sv['scenario.captionHomework'],
    homeworkTray: true,
    phoneView: 'item',
    sessionNotes: [],
  },
  '06-call-quiet-work': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [KLOCKAN_ITEM, DIVISION_ITEM],
    activeItemId: DIVISION_ITEM.id,
    pose: 'waiting',
    pill: WAITING_PILL,
    caption: sv['scenario.captionQuietWork'],
    homeworkTray: false,
    phoneView: 'item',
    sessionNotes: [],
  },
  '07-session-end': {
    profiles: [SCENARIO_LEARNER],
    learner: SCENARIO_LEARNER,
    items: [KLOCKAN_ITEM, DIVISION_ITEM],
    activeItemId: DIVISION_ITEM.id,
    pose: 'greeting',
    pill: null,
    caption: '',
    homeworkTray: false,
    phoneView: 'fox',
    sessionNotes: SESSION_NOTES,
  },
};

/**
 * Canonical replayable user scenario ("Noa, grade 5 — math homework").
 * Step metadata comes from `scenarioSteps.json`, shared with
 * `server/scripts/capture_atlas.py` so titles and descriptions cannot drift.
 */
export const MATH_HOMEWORK_SCENARIO: ScenarioStep[] = (stepMeta as StepMeta[]).map((meta) => ({
  ...meta,
  ...STEP_STATES[meta.id],
}));

export function findScenarioStep(stepId: string | null): ScenarioStep {
  if (stepId) {
    const exact = MATH_HOMEWORK_SCENARIO.find((s) => s.id === stepId);
    if (exact) return exact;
  }
  return MATH_HOMEWORK_SCENARIO[0];
}

/**
 * Fictional math workbook photo (SVG image fixture) for the homework tray step.
 * Fixture-only: intentionally depicts a photographed textbook page with equations.
 */
export function makeSampleHomeworkFile(): File {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="320" viewBox="0 0 480 320">
    <defs>
      <pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse">
        <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#c8d8e8" stroke-width="1"/>
      </pattern>
    </defs>
    <rect width="480" height="320" fill="#fbf8f0"/>
    <rect width="480" height="320" fill="url(#g)"/>
    <line x1="56" y1="0" x2="56" y2="320" stroke="#e39a8e" stroke-width="2"/>
    <text x="76" y="64" font-family="Georgia, serif" font-size="22" font-weight="bold" fill="#22314a">Matteboken s. 42</text>
    <text x="76" y="122" font-family="monospace" font-size="24" fill="#22314a">3)  84 / 4 = ___</text>
    <text x="76" y="176" font-family="monospace" font-size="24" fill="#22314a">4)  96 / 3 = ___</text>
    <text x="76" y="230" font-family="monospace" font-size="24" fill="#22314a">5)  3x + 5 = 20</text>
  </svg>`;
  return new File([svg], 'mattelaxa-s42.svg', { type: 'image/svg+xml' });
}
