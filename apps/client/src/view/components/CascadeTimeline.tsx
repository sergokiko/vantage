import { Check, CircleDashed, Hand, X } from 'lucide-react';
import { motion } from 'motion/react';

import { shownLines, stageViews, type StageState, type StageView } from '@/domain/cascade';
import type { Job, JobEvent } from '@/domain/model';

import { Spinner } from '../ui/Spinner';

const ICON: Record<StageState, React.ReactNode> = {
  pending: <CircleDashed className="size-4 text-ink-500" />,
  active: <Spinner className="size-4 text-accent-400" />,
  done: <Check className="size-4 text-accent-400" />,
  skipped: <span className="size-1.5 rounded-full bg-ink-500" />,
  waiting: <Hand className="size-4 text-warn-400" />,
  failed: <X className="size-4 text-bad-400" />,
};

function EvidenceChips({ event }: { event: JobEvent }) {
  const entries = Object.entries(event.data).filter(
    ([k, v]) =>
      k !== 'fraction' &&
      v !== null &&
      (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean'),
  );
  if (!entries.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {entries.slice(0, 5).map(([k, v]) => (
        <span key={k} className="tnum rounded-md bg-white/6 px-1.5 py-0.5 font-mono text-[11px] text-ink-300">
          {k}: {typeof v === 'number' ? Number(v.toFixed(3)) : String(v)}
        </span>
      ))}
    </div>
  );
}

function Stage({ view, last }: { view: StageView; last: boolean }) {
  const shown = shownLines(view);
  const latestProgress =
    view.state === 'active' ? view.events.findLast((e) => e.kind === 'progress') : undefined;
  const fraction = latestProgress?.data['fraction'];
  return (
    <li className="relative flex gap-3 pb-4" data-testid={`stage-${view.id}`} data-state={view.state}>
      {!last && <span className="absolute top-6 bottom-0 left-[11px] w-px bg-white/8" aria-hidden />}
      <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-ink-800 ring-1 ring-white/10">
        {ICON[view.state]}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <span
            className={`text-[13px] font-medium ${view.state === 'pending' || view.state === 'skipped' ? 'text-ink-400' : 'text-ink-50'}`}
          >
            {view.title}
          </span>
          {view.state === 'skipped' && <span className="text-[11px] text-ink-500">not needed</span>}
        </div>
        {view.state === 'pending' && <p className="text-xs text-ink-500">{view.description}</p>}
        {shown.map(({ key, event: e }) => (
          <motion.div
            key={key}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            className="mt-1"
          >
            <p className="text-xs leading-snug text-ink-300">{e.message}</p>
            {e.kind === 'evidence' && <EvidenceChips event={e} />}
          </motion.div>
        ))}
        {typeof fraction === 'number' && (
          <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-white/8">
            <motion.div
              className="h-full bg-accent-400"
              animate={{ width: `${Math.round(fraction * 100)}%` }}
            />
          </div>
        )}
      </div>
    </li>
  );
}

export function CascadeTimeline({ job }: { job: Job }) {
  const views = stageViews(job);
  return (
    <ol aria-label="Progress" className="mt-1">
      {views.map((v, i) => (
        <Stage key={v.id} view={v} last={i === views.length - 1} />
      ))}
    </ol>
  );
}
