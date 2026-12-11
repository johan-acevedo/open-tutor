import type { BandId } from './bands';
import type { Profile } from './db';
import type { BoardItem, Note } from './protocol';
import type { Pill, Pose } from './avatarState';
import { divisionBody, klockanBody } from 'virtual:screen-demo';
import { sv } from './locales/sv';

export type ScenarioStepId =
  | '01-landing-first'
  | '02-landing-returning'
  | '03-call-greeting'
  | '04-call-smart-screen'
  | '05-call-homework-tray'
  | '06-call-quiet-work'
  | '07-session-end';

export type ScenarioStep = {
  id: ScenarioStepId;
  title: string;
  description: string;
  band: BandId;
  phase: 'profiles' | 'live' | 'ended';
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

/**
 * Canonical replayable user scenario ("Noa, åk 5 — matteläxa").
 * Shared between Vitest scenario tests, interactive browser playback
 * (`?scenario=math-homework&step=...`), and CI visual atlas capture
 * (`server/scripts/capture_atlas.py`).
 */
export const MATH_HOMEWORK_SCENARIO: ScenarioStep[] = [
  {
    id: '01-landing-first',
    title: 'First visit landing (primary band)',
    description: 'Warm paper start page for a new learner arriving at /ak1-6 with the fox companion.',
    band: 'primary',
    phase: 'profiles',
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
  {
    id: '02-landing-returning',
    title: 'Returning learner landing (Noa)',
    description: 'Start page welcoming returning learner Noa with recent study notes.',
    band: 'primary',
    phase: 'profiles',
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
  {
    id: '03-call-greeting',
    title: 'Active call — greeting',
    description: 'Live voice session arrival stage: companion greets Noa before the first board page.',
    band: 'primary',
    phase: 'live',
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
  {
    id: '04-call-smart-screen',
    title: 'Active call — Smart Screen teaching',
    description: 'Mid-lesson teaching stage with interactive Smart Screen clock page and companion pointing.',
    band: 'primary',
    phase: 'live',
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
  {
    id: '05-call-homework-tray',
    title: 'Active call — homework tray open',
    description: 'Learner has picked a photo of their math workbook and is about to share it with the tutor.',
    band: 'primary',
    phase: 'live',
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
  {
    id: '06-call-quiet-work',
    title: 'Active call — quiet work on division',
    description: 'Second Smart Screen page (division) while the companion waits quietly for Noa to calculate.',
    band: 'primary',
    phase: 'live',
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
  {
    id: '07-session-end',
    title: 'Lesson ended — saved study notes',
    description: 'Session end card summarizing what Noa practiced and what to try next time.',
    band: 'primary',
    phase: 'ended',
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
];

export function findScenarioStep(stepId: string | null): ScenarioStep {
  if (stepId) {
    const exact = MATH_HOMEWORK_SCENARIO.find((s) => s.id === stepId);
    if (exact) return exact;
  }
  return MATH_HOMEWORK_SCENARIO[0];
}

/** Fictional math workbook photo (SVG image file) for the homework tray step. */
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
