import { Check } from 'lucide-react';
import { useState } from 'react';

import { useSubmitInput } from '@/app/jobs/queries';
import { fromClip, spanSummary, toClip, type Span } from '@/domain/clip';
import type { ChooseClipRequest, Job } from '@/domain/model';

import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { TrimFrame } from './TrimFrame';
import { VideoTrimmer } from './VideoTrimmer';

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
            {spanSummary(span, request.durationS)}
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
