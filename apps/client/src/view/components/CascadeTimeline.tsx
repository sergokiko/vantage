import { stageViews } from '@/domain/cascade';
import type { Job } from '@/domain/model';

import { CascadeStage } from './CascadeStage';

/** The job's progress as a list of steps, from reading the file to checking the altitude. */
export function CascadeTimeline({ job }: { job: Job }) {
  const views = stageViews(job);
  return (
    <ol aria-label="Progress" className="mt-1">
      {views.map((v, i) => (
        <CascadeStage key={v.id} view={v} last={i === views.length - 1} />
      ))}
    </ol>
  );
}
