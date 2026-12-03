import { useSession } from '@/app/session/useSession';
import { spanSummary } from '@/domain/clip';

import { TrimFrame } from './TrimFrame';
import { VideoTrimmer } from './VideoTrimmer';

/** A video picked for upload: trim it before it is sent ("Locate the camera" sends the part). */
export function DraftTrimWorkspace() {
  const draft = useSession((s) => s.videoDraft);
  const setSpan = useSession((s) => s.setDraftSpan);
  const setDuration = useSession((s) => s.setDraftDuration);
  if (!draft) return null;
  return (
    <TrimFrame
      question="Drone videos are often several flights cut together. Drag the yellow handles to the first and last moment of one flight; only that part is located."
      footer={
        <p className="text-[13px] text-ink-200" data-testid="trim-summary">
          {spanSummary(draft.span, draft.duration)}{' '}
          <span className="text-ink-400">Then press “Locate the camera”.</span>
        </p>
      }
    >
      <VideoTrimmer
        src={draft.url}
        duration={draft.duration}
        span={draft.span}
        onSpanChange={setSpan}
        onDuration={setDuration}
      />
    </TrimFrame>
  );
}
