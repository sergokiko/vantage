import { Check, Scissors } from 'lucide-react';
import { useState, type ReactNode } from 'react';

import { useSubmitInput } from '@/app/jobs/queries';
import { useSession } from '@/app/session/useSession';
import { formatClock, fromClip, toClip, type Span } from '@/domain/clip';
import type { ChooseClipRequest, Job } from '@/domain/model';

import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { VideoTrimmer } from './VideoTrimmer';

function TrimFrame({
  question,
  children,
  footer,
}: {
  question: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div
      className="glass absolute top-20 right-4 bottom-10 z-10 flex w-[min(640px,calc(100vw-460px))] flex-col overflow-hidden max-md:inset-x-2 max-md:top-16 max-md:bottom-2 max-md:z-20 max-md:w-auto"
      data-testid="trim-workspace"
    >
      <div className="border-b border-white/6 p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Scissors className="size-4 text-warn-400" /> Choose one flight
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-ink-300">{question}</p>
      </div>
      <div className="flex-1 overflow-y-auto p-4">{children}</div>
      <div className="border-t border-white/6 p-4">{footer}</div>
    </div>
  );
}

function summary(span: Span | null, duration: number | null): string {
  if (!span || !duration) return 'Loading the video…';
  const whole = span.start <= 0.05 && span.end >= duration - 0.05;
  return whole
    ? `The whole video (${formatClock(duration)}) will be located.`
    : `Locating ${formatClock(span.start)}–${formatClock(span.end)}, ${(span.end - span.start).toFixed(0)} s of ${formatClock(duration)}.`;
}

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
          {summary(draft.span, draft.duration)}{' '}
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

/** The server asks which flight to locate (a downloaded link, or an upload sent without a part). */
export function ClipQuestionWorkspace({ job, request }: { job: Job; request: ChooseClipRequest }) {
  const [span, setSpan] = useState<Span>(() => fromClip(request.suggested, request.durationS));
  const submit = useSubmitInput(job.id);
  return (
    <TrimFrame
      question={request.question}
      footer={
        <div className="flex items-center gap-3">
          <p className="flex-1 text-[13px] text-ink-200" data-testid="trim-summary">
            {summary(span, request.durationS)}
          </p>
          <Button
            variant="primary"
            disabled={submit.isPending}
            onClick={() => submit.mutate({ kind: 'clip', ...toClip(span, request.durationS) })}
            icon={submit.isPending ? <Spinner /> : <Check className="size-4" />}
          >
            Locate this flight
          </Button>
        </div>
      }
    >
      <VideoTrimmer
        src={request.videoUrl}
        duration={request.durationS}
        span={span}
        onSpanChange={setSpan}
        takes={request.takes}
      />
      {submit.error && (
        <p className="mt-3 rounded-lg bg-bad-400/10 px-3 py-2 text-[13px] text-bad-400" role="alert">
          {submit.error.message}
        </p>
      )}
    </TrimFrame>
  );
}
