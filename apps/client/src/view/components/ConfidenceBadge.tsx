import { CONFIDENCE_STYLE, PROVENANCE_LABEL } from '@/domain/cascade';
import type { Confidence } from '@/domain/model';

import { Tooltip } from '../ui/Tooltip';

const TONE = {
  good: 'bg-accent-400/15 text-accent-300 ring-accent-400/30',
  ok: 'bg-warn-400/15 text-warn-400 ring-warn-400/30',
  weak: 'bg-bad-400/15 text-bad-400 ring-bad-400/30',
} as const;

export function ConfidenceBadge({ confidence, provenance }: { confidence: Confidence; provenance: string }) {
  const style = CONFIDENCE_STYLE[confidence.level];
  return (
    <Tooltip
      content={
        <div className="space-y-1">
          <p className="font-medium">{confidence.label}</p>
          {confidence.reasons.map((r) => (
            <p key={r} className="text-ink-300">
              • {r}
            </p>
          ))}
        </div>
      }
    >
      <span
        className={`inline-flex cursor-help items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ${TONE[style.tone]}`}
        data-testid="confidence"
      >
        <span className="size-1.5 rounded-full bg-current" />
        {PROVENANCE_LABEL[provenance] ?? provenance} · {style.label.toLowerCase()}
      </span>
    </Tooltip>
  );
}
