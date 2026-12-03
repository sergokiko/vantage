import * as Dialog from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import { useState } from 'react';

import type { Quality } from '@/domain/model';

const TABS = [
  {
    key: 'overlay',
    title: 'Overlay',
    text: 'Your image blended 50/50 with the 3D render from the solved pose. Edges should line up.',
  },
  {
    key: 'matches',
    title: 'Matches',
    text: 'Points matched between your image (left) and the 3D render (right) that agree with the pose.',
  },
  { key: 'render', title: '3D render', text: 'What the 3D city looks like from the solved camera.' },
] as const;

export function DebugDialog({
  open,
  onOpenChange,
  artifacts,
  quality,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  artifacts: Record<string, string>;
  quality: Quality | null;
}) {
  const tabs = TABS.filter((t) => artifacts[t.key]);
  const [tab, setTab] = useState<string>(tabs[0]?.key ?? 'overlay');
  const active = tabs.find((t) => t.key === tab) ?? tabs[0];
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="glass fixed top-1/2 left-1/2 z-50 w-[min(1100px,92vw)] -translate-x-1/2 -translate-y-1/2 p-5">
          <div className="flex items-start justify-between">
            <div>
              <Dialog.Title className="text-lg font-semibold">Why this pose?</Dialog.Title>
              <Dialog.Description className="mt-1 text-[13px] text-ink-300">
                {quality
                  ? `${quality.inliers} consistent matches, median reprojection error ${quality.reprojectionPx.toFixed(1)} px, covering ${(quality.coverage * 100).toFixed(0)}% of the image.`
                  : 'Evidence from matching your image against the 3D city.'}
              </Dialog.Description>
            </div>
            <Dialog.Close
              className="rounded-lg p-1.5 text-ink-400 hover:bg-white/8 hover:text-ink-50"
              aria-label="Close"
            >
              <X className="size-5" />
            </Dialog.Close>
          </div>
          <div className="mt-4 flex gap-1" role="tablist">
            {tabs.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={t.key === active?.key}
                onClick={() => setTab(t.key)}
                className={`rounded-lg px-3 py-1.5 text-[13px] ${t.key === active?.key ? 'bg-white/12 text-ink-50' : 'text-ink-400 hover:text-ink-100'}`}
              >
                {t.title}
              </button>
            ))}
          </div>
          {active && (
            <figure className="mt-3">
              <img
                src={artifacts[active.key]}
                alt={active.title}
                className="max-h-[68vh] w-full rounded-xl object-contain ring-1 ring-white/10"
              />
              <figcaption className="mt-2 text-xs text-ink-400">{active.text}</figcaption>
            </figure>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
