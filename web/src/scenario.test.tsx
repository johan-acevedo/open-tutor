import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ScenarioPlayer from './components/ScenarioPlayer';
import { MATH_HOMEWORK_SCENARIO } from './scenarios';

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
  });

  it.each(MATH_HOMEWORK_SCENARIO)('renders desktop step $id ($title) cleanly', (step) => {
    stubMatchMedia(false);
    const { container } = render(<ScenarioPlayer stepId={step.id} />);
    const root = container.querySelector('[data-scenario-step]');
    expect(root?.getAttribute('data-scenario-step')).toBe(step.id);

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
});
