import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import ScenarioPlayer from './components/ScenarioPlayer';
import { MATH_HOMEWORK_SCENARIO, findScenarioStep } from './scenarios';

// jsdom does not implement URL.createObjectURL / revokeObjectURL or matchMedia.
if (typeof URL.createObjectURL !== 'function') {
  URL.createObjectURL = vi.fn(() => 'blob:mock-homework');
  URL.revokeObjectURL = vi.fn();
}
function stubMatchMedia(mobile: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn((query: string) => ({
      matches: mobile ? /max-width|portrait/i.test(query) : false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  });
}

describe('ScenarioPlayer — replayable math-homework user scenario', () => {
  afterEach(() => {
    cleanup();
    document.documentElement.classList.remove('ot-doc-scroll');
    window.history.replaceState(null, '', '/');
  });

  it.each(MATH_HOMEWORK_SCENARIO)('renders desktop step $id ($title) cleanly', async (step) => {
    stubMatchMedia(false);
    const { container } = render(<ScenarioPlayer stepId={step.id} />);
    const root = container.querySelector('[data-scenario-step]');
    expect(root?.getAttribute('data-scenario-step')).toBe(step.id);
    await waitFor(() => {
      expect(root?.getAttribute('data-scenario-ready')).toBe('1');
    });

    if (step.phase === 'profiles') {
      expect(document.documentElement.classList.contains('ot-doc-scroll')).toBe(true);
    } else {
      expect(document.documentElement.classList.contains('ot-doc-scroll')).toBe(false);
    }

    if (step.caption) {
      expect(container.textContent).toContain(step.caption);
    }
    if (step.homeworkTray) {
      expect(screen.getByText('mattelaxa-s42.svg')).toBeTruthy();
    }
    if (step.phase === 'ended') {
      expect(container.textContent).toContain('Klockan halv sju');
    }
  });

  it.each(MATH_HOMEWORK_SCENARIO)('renders mobile step $id ($title) cleanly', (step) => {
    stubMatchMedia(true);
    const { container } = render(<ScenarioPlayer stepId={step.id} />);
    const root = container.querySelector('[data-scenario-step]');
    expect(root?.getAttribute('data-scenario-step')).toBe(step.id);
    expect(root?.classList.contains('ot-phone')).toBe(true);
  });

  it('falls back to the first step for an unknown step id', () => {
    expect(findScenarioStep('does-not-exist').id).toBe('01-landing-first');
    expect(findScenarioStep(null).id).toBe('01-landing-first');
  });

  it('mounts ScenarioPlayer cleanly when App opens ?scenario=math-homework', () => {
    stubMatchMedia(false);
    window.history.replaceState(null, '', '/?scenario=math-homework&step=04-call-smart-screen');
    const { container } = render(<App />);
    expect(container.querySelector('[data-scenario-step="04-call-smart-screen"]')).toBeTruthy();
  });
});
