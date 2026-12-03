import { X } from 'lucide-react';

/** The small "×" that takes a picked file off the list. */
export function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="-mr-1 grid size-6 shrink-0 place-items-center rounded-md text-ink-400 hover:bg-white/10 hover:text-ink-50"
    >
      <X className="size-3.5" />
    </button>
  );
}
