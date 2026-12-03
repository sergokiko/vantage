import { Scissors } from 'lucide-react';
import type { ReactNode } from 'react';

/** The panel both flight pickers share: the question, the trimmer, and a footer. */
export function TrimFrame({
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
