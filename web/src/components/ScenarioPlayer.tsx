import { useEffect, useMemo, useState } from 'react';
import { BandProvider } from '../BandContext';
import { bandConfig, type BandId } from '../bands';
import { layoutMode } from '../avatarState';
import { useViewport } from '../useViewport';
import { usePhoneStage } from '../phoneStage';
import Brand from './Brand';
import TopMenu from './TopMenu';
import LandingPage from './LandingPage';
import CallStage from './CallStage';
import PhoneStage from './PhoneStage';
import BottomBar from './BottomBar';
import HomeworkTray, { type HomeworkDraft } from './HomeworkTray';
import EndCard from './EndCard';
import { findScenarioStep, makeSampleHomeworkFile, type ScenarioStep } from '../scenarios';

type Props = {
  stepId: string | null;
  bandOverride?: BandId | null;
};

/**
 * Replays a deterministic step from the canonical user scenario using the real
 * production components (no LiveKit, no API keys, zero extra UI chrome).
 *
 * Used by:
 * - CI visual atlas capture (`server/scripts/capture_atlas.py`)
 * - Vitest scenario tests (`web/src/scenario.test.tsx`)
 * - Manual inspection (`?scenario=math-homework&step=04-call-smart-screen`)
 */
export default function ScenarioPlayer({ stepId, bandOverride }: Props) {
  const step: ScenarioStep = useMemo(() => findScenarioStep(stepId), [stepId]);
  const band: BandId = bandOverride ?? step.band;
  const config = bandConfig(band);
  const { mobile, portrait, keyboard } = useViewport();
  const phonePortrait = mobile && portrait;
  const [ready, setReady] = useState(false);

  const stage = usePhoneStage({
    hasItem: step.items.length > 0,
    itemSignal: 0,
    initial: step.phoneView,
  });

  const paperView = step.phase === 'profiles';
  const inSession = step.phase === 'live';

  useEffect(() => {
    try {
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', paperView ? '#f6f1e7' : '#171411');
      document.documentElement.classList.toggle('ot-doc-scroll', paperView);
    } catch {
      /* ignore */
    }
    const raf = requestAnimationFrame(() => setReady(true));
    return () => {
      cancelAnimationFrame(raf);
      try {
        document.documentElement.classList.remove('ot-doc-scroll');
      } catch {
        /* ignore */
      }
    };
  }, [paperView, step.id]);

  const draft: HomeworkDraft | null = useMemo(
    () => (step.homeworkTray ? { kind: 'files', files: [makeSampleHomeworkFile()], source: 'photo' } : null),
    [step.homeworkTray],
  );

  const homeworkTray = draft ? (
    <HomeworkTray
      draft={draft}
      busy={false}
      onCamera={() => {}}
      onFiles={() => {}}
      onCancel={() => {}}
      onSend={() => {}}
      onRemove={() => {}}
    />
  ) : null;

  const mode = layoutMode(step.items.length);

  return (
    <BandProvider band={band}>
      <div
        data-band={band}
        data-scenario-step={step.id}
        data-scenario-ready={ready ? '1' : '0'}
        className={`ot-root${mobile ? ' ot-phone' : ''}${phonePortrait ? ' ot-phone-portrait' : ''}${keyboard ? ' ot-keyboard' : ''}${inSession ? ' ot-in-session' : ''}`}
      >
        {step.phase !== 'profiles' && (
          <header className="ot-topbar">
            <div className="ot-topbar-inner">
              <Brand />
              {inSession && (
                <div className="ot-topbar-right">
                  <TopMenu
                    items={step.items}
                    dragOver={false}
                    onCamera={() => {}}
                    onFiles={() => {}}
                    onSwitchStudent={() => {}}
                    switchLabel={config.copy.switchStudent}
                  />
                </div>
              )}
            </div>
          </header>
        )}

        {step.phase === 'profiles' && (
          <LandingPage
            profiles={step.profiles}
            band={config}
            onPick={() => {}}
            starting={false}
            startOpen={false}
            assumeId={step.profiles[0]?.id}
            onSwitch={() => {}}
            onNotYou={() => {}}
            ignoreLastId
            onBandLink={() => {}}
          />
        )}

        {step.phase === 'live' && phonePortrait && (
          <PhoneStage
            learnerName={step.learner.name}
            items={step.items}
            focused={null}
            mode={mode}
            stage={draft ? { ...stage, view: 'item', foxView: false } : stage}
            pose={step.pose}
            pill={step.pill ?? { label: '', icon: 'ear', tone: 'cyan', animateBars: false }}
            caption={step.caption}
            captionFading={false}
            activeItemId={step.activeItemId}
            onItemMounted={() => {}}
            onResourceClosed={() => {}}
            onItemFailed={() => {}}
            registerPageFrame={() => {}}
            onPageAnswer={() => {}}
            overlay={homeworkTray}
          />
        )}

        {step.phase === 'live' && !phonePortrait && (
          <CallStage
            learnerName={step.learner.name}
            items={step.items}
            focused={null}
            mode={mode}
            pose={step.pose}
            pill={step.pill ?? { label: '', icon: 'ear', tone: 'cyan', animateBars: false }}
            caption={step.caption}
            captionFading={false}
            activeItemId={step.activeItemId}
            onItemMounted={() => {}}
            onResourceClosed={() => {}}
            onItemFailed={() => {}}
            registerPageFrame={() => {}}
            onPageAnswer={() => {}}
            overlay={homeworkTray}
          />
        )}

        {step.phase === 'ended' && (
          <EndCard
            learnerName={step.learner.name}
            notes={step.sessionNotes}
            onBack={() => {}}
            band={band}
            endReason="user"
          />
        )}

        {step.phase === 'live' && (
          <BottomBar
            micEnabled
            mobile={mobile}
            micBlocked={false}
            sending={false}
            ending={false}
            onSendText={() => {}}
            onToggleMic={() => {}}
            onAttach={() => {}}
            onEnd={() => {}}
          />
        )}
      </div>
    </BandProvider>
  );
}
