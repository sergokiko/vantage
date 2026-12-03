import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { KeyboardEvent, PointerEvent } from 'react';

import { cn } from '@/core/format';
import { formatClock, type Handle } from '@/domain/clip';

interface HandleGripProps {
  handle: Handle;
  time: number;
  duration: number;
  active: boolean;
  onGrab(handle: Handle, e: PointerEvent<HTMLDivElement>): void;
  onDrag(handle: Handle, e: PointerEvent<HTMLDivElement>): void;
  onRelease(): void;
  onNudge(handle: Handle, e: KeyboardEvent<HTMLDivElement>): void;
}

/** A trimmer handle: dragged with the pointer, nudged with the arrow keys, read out as a slider. */
export function HandleGrip({
  handle,
  time,
  duration,
  active,
  onGrab,
  onDrag,
  onRelease,
  onNudge,
}: HandleGripProps) {
  const start = handle === 'start';
  return (
    <div
      role="slider"
      tabIndex={0}
      aria-label={start ? 'Start of the flight' : 'End of the flight'}
      aria-valuemin={0}
      aria-valuemax={Math.round(duration * 10) / 10}
      aria-valuenow={Math.round(time * 10) / 10}
      aria-valuetext={formatClock(time, true)}
      className={cn(
        'pointer-events-auto absolute -inset-y-[3px] grid w-4 cursor-ew-resize place-items-center bg-warn-400 text-ink-950',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white',
        start ? 'right-full rounded-l-md' : 'left-full rounded-r-md', // outside the chosen part
        active && 'brightness-110',
      )}
      onPointerDown={(e) => onGrab(handle, e)}
      onPointerMove={(e) => onDrag(handle, e)}
      onPointerUp={onRelease}
      onPointerCancel={onRelease}
      onKeyDown={(e) => onNudge(handle, e)}
    >
      {start ? (
        <ChevronLeft className="size-4" strokeWidth={3} />
      ) : (
        <ChevronRight className="size-4" strokeWidth={3} />
      )}
    </div>
  );
}
