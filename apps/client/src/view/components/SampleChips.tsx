import { Clapperboard, Film, ImageIcon, ImageOff } from 'lucide-react';
import { useState } from 'react';

import type { Sample } from '@/domain/model';

import { Spinner } from '../ui/Spinner';

const ICON: Record<string, React.ReactNode> = {
  'photo-gps': <ImageIcon className="size-4 text-accent-400" />,
  'photo-plain': <ImageOff className="size-4 text-hint-400" />,
  'video-srt': <Clapperboard className="size-4 text-warn-400" />,
  'video-plain': <Film className="size-4 text-hint-400" />,
};

async function toFiles(sample: Sample): Promise<File[]> {
  return Promise.all(
    sample.files.map(async (url) => {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`could not load ${url}`);
      const blob = await res.blob();
      return new File([blob], url.split('/').pop() ?? 'sample', { type: blob.type });
    }),
  );
}

/** Demo mode: one-click samples rendered inside the synthetic city, with known ground truth. */
export function SampleChips({
  samples,
  onPick,
  disabled,
}: {
  samples: Sample[];
  onPick: (files: File[], sample: Sample) => void;
  disabled: boolean;
}) {
  const [loading, setLoading] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  if (!samples.length) return null;
  return (
    <div className="mt-5">
      <p className="text-[11px] font-semibold tracking-widest text-ink-500 uppercase">Try a sample</p>
      <div className="mt-2 grid gap-2">
        {samples.map((s) => (
          <button
            key={s.id}
            type="button"
            disabled={disabled || loading !== null}
            onClick={() => {
              setLoading(s.id);
              setFailed(false);
              toFiles(s)
                .then((files) => onPick(files, s))
                .catch(() => setFailed(true))
                .finally(() => setLoading(null));
            }}
            className="flex w-full min-w-0 items-center gap-3 rounded-xl bg-white/4 px-3 py-2.5 text-left ring-1 ring-white/8 transition hover:bg-white/8 hover:ring-white/15 disabled:opacity-50"
            data-testid={`sample-${s.id}`}
          >
            {loading === s.id ? <Spinner className="size-4 text-ink-300" /> : ICON[s.id]}
            <span className="min-w-0 flex-1 overflow-hidden">
              <span className="block text-[13px] font-medium">{s.title}</span>
              <span className="block truncate text-xs text-ink-400">{s.description}</span>
            </span>
          </button>
        ))}
      </div>
      {failed && (
        <p className="mt-2 text-xs text-bad-400" role="alert">
          Sorry, could not load the sample. Is the demo server running?
        </p>
      )}
    </div>
  );
}
