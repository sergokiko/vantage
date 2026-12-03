import {
  ArrowLeft,
  EyeOff,
  FileVideo,
  ImageIcon,
  Link2,
  RotateCcw,
  Square,
  TriangleAlert,
} from 'lucide-react';
import { motion } from 'motion/react';
import { useEffect } from 'react';

import { useCancelJob } from '@/app/jobs/queries';
import { useSession } from '@/app/session/useSession';
import { progressOf } from '@/domain/cascade';
import { isTerminal, type Job } from '@/domain/model';

import { Button } from '../ui/Button';
import { CascadeTimeline } from './CascadeTimeline';
import { Panel } from './Panel';
import { RegionPrompt } from './RegionPrompt';
import { ResultCard } from './ResultCard';
import { useNarrowScreen } from '../useNarrowScreen';

const STATUS_TEXT: Record<Job['status'], string> = {
  queued: 'Queued',
  running: 'Working',
  awaiting_input: 'Needs your help',
  done: 'Located',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

export function JobPanel({ job }: { job: Job }) {
  const reset = useSession((s) => s.reset);
  const preview = useSession((s) => s.localPreviewUrl);
  const cancel = useCancelJob(job.id);
  const isVideo = job.media?.kind === 'video' || job.sourceUrl !== null;
  const thumb = !isVideo ? (preview ?? job.media?.url ?? null) : null;
  const progress = progressOf(job);
  const droneView = useSession((s) => s.droneView);
  const setDroneView = useSession((s) => s.setDroneView);
  const setCollapsed = useSession((s) => s.setPanelCollapsed);
  const narrow = useNarrowScreen();
  // A folded panel comes back when it holds something to see or answer: the result, an error, a pin.
  const needsPanel =
    job.status === 'done' ||
    job.status === 'failed' ||
    (job.status === 'awaiting_input' && job.pendingInput?.kind === 'choose_region');
  useEffect(() => {
    if (needsPanel) setCollapsed(false);
  }, [needsPanel, setCollapsed]);

  if (droneView && job.status === 'done') {
    // Looking through the drone's camera: get out of the way, keep a way back.
    return (
      <motion.div
        initial={{ opacity: 0, y: -8 }}
        animate={{ opacity: 1, y: 0 }}
        className={`glass absolute z-10 flex items-center gap-3 py-2 pr-2 pl-3 ${narrow ? 'inset-x-2 bottom-[60px]' : 'top-20 left-4'}`}
        data-testid="compact-panel"
      >
        <span className="max-w-56 truncate text-[13px] font-medium">{job.media?.filename}</span>
        <span className="text-xs text-ink-400">{job.result?.photo ? 'view from drone' : 'riding along'}</span>
        <Button
          size="sm"
          variant="secondary"
          onClick={() => setDroneView(false)}
          icon={<EyeOff className="size-3.5" />}
        >
          Show details
        </Button>
      </motion.div>
    );
  }

  return (
    <Panel
      wide={job.status === 'done'}
      label={`${STATUS_TEXT[job.status]} · ${job.media?.filename ?? 'video link'}`} // status first: names run long
    >
      <div className="border-b border-white/6 p-4">
        <div className="flex items-center gap-3">
          <div className="grid size-12 shrink-0 place-items-center overflow-hidden rounded-xl bg-ink-800 ring-1 ring-white/10">
            {thumb ? (
              <img src={thumb} alt="" className="h-full w-full object-cover" />
            ) : job.sourceUrl ? (
              <Link2 className="size-5 text-ink-400" />
            ) : isVideo ? (
              <FileVideo className="size-5 text-ink-400" />
            ) : (
              <ImageIcon className="size-5 text-ink-400" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" title={job.media?.filename ?? job.sourceUrl ?? ''}>
              {job.media?.filename ?? job.sourceUrl}
            </p>
            <p className="text-xs text-ink-400" data-testid="job-status">
              {STATUS_TEXT[job.status]}
              {job.capture?.model ? ` · ${job.capture.make ?? ''} ${job.capture.model}`.trimEnd() : ''}
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={reset}
            icon={<ArrowLeft className="size-4" />}
            aria-label="New search"
          >
            New
          </Button>
        </div>
        {!isTerminal(job.status) && (
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-white/8">
            <div
              className="h-full bg-accent-400 transition-all duration-500"
              style={{ width: `${Math.round(progress * 100)}%` }}
            />
          </div>
        )}
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {job.status === 'done' && job.result && <ResultCard job={job} result={job.result} />}
        {job.status === 'awaiting_input' && job.pendingInput?.kind === 'choose_region' && (
          <RegionPrompt job={job} request={job.pendingInput} />
        )}
        {job.status === 'awaiting_input' && job.pendingInput?.kind === 'choose_clip' && (
          <div className="rounded-xl bg-warn-400/10 p-3 text-[13px] text-warn-400 ring-1 ring-warn-400/25">
            Choose the flight to locate in the panel on the right.
          </div>
        )}
        {job.status === 'awaiting_input' && job.pendingInput?.kind === 'pair_points' && (
          <div className="rounded-xl bg-warn-400/10 p-3 text-[13px] text-warn-400 ring-1 ring-warn-400/25">
            Automatic matching wasn't sure. Pair a few points in the workspace on the right.
          </div>
        )}
        {(job.status === 'failed' || job.status === 'cancelled') && (
          <div className="rounded-xl bg-bad-400/10 p-3 ring-1 ring-bad-400/25" role="alert">
            <p className="flex items-center gap-2 text-sm font-medium text-bad-400">
              <TriangleAlert className="size-4" />{' '}
              {job.status === 'cancelled' ? 'Cancelled' : 'Could not locate this file'}
            </p>
            {job.error && <p className="mt-1 text-[13px] text-ink-300">{job.error.message}</p>}
            <Button size="sm" className="mt-3" onClick={reset} icon={<RotateCcw className="size-3.5" />}>
              Try another file
            </Button>
          </div>
        )}
        <section>
          <h2 className="mb-2 text-[11px] font-semibold tracking-widest text-ink-500 uppercase">
            {job.status === 'done' ? 'How it was found' : 'Progress'}
          </h2>
          <CascadeTimeline job={job} />
        </section>
      </div>

      {!isTerminal(job.status) && (
        <div className="border-t border-white/6 p-3">
          <Button
            variant="ghost"
            size="sm"
            className="w-full"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate()}
            icon={<Square className="size-3.5" />}
          >
            Cancel
          </Button>
        </div>
      )}
    </Panel>
  );
}
