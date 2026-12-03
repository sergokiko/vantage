import type { JobEvent } from '@/domain/model';

/** The numbers behind a step ("inliers: 278"), shown under its message. */
export function EvidenceChips({ event }: { event: JobEvent }) {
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
