import { ChevronLeft, ChevronUp, PanelLeftOpen } from 'lucide-react';
import { motion } from 'motion/react';
import type { ReactNode } from 'react';

import { useSession } from '@/app/session/useSession';

import { useNarrowScreen } from '../useNarrowScreen';
import { useSheetGestures } from './useSheetGestures';

/**
 * The floating panel every workflow state renders into: on the left on a desktop, a bottom sheet on
 * a phone (above the map's credit line, which Google requires to stay visible). It folds away to
 * show the map; on a phone its grabber is tapped or pulled down for that. `label` (what is going on)
 * stays on the tab that brings it back.
 */
export function Panel({
  children,
  wide = false,
  label,
}: {
  children: ReactNode;
  wide?: boolean;
  label: string;
}) {
  const collapsed = useSession((s) => s.panelCollapsed);
  const setCollapsed = useSession((s) => s.setPanelCollapsed);
  const narrow = useNarrowScreen();
  const gestures = useSheetGestures({ hide: () => setCollapsed(true), show: () => setCollapsed(false) });

  if (collapsed) {
    return (
      <motion.button
        type="button"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={() => setCollapsed(false)}
        {...(narrow ? gestures.tab : {})}
        aria-label={`Show panel: ${label}`}
        data-testid="panel-tab"
        className={
          narrow
            ? 'glass absolute inset-x-2 bottom-[60px] z-10 flex touch-none items-center justify-center gap-2 px-3 py-3 text-[13px] font-medium ring-1 ring-accent-400/50'
            : 'glass absolute top-20 left-4 z-10 flex max-w-80 items-center gap-2 px-3 py-2.5 text-[13px] font-medium ring-1 ring-accent-400/50 hover:bg-white/6 hover:ring-accent-400'
        }
      >
        {narrow ? (
          <ChevronUp className="size-4 shrink-0 text-accent-400" />
        ) : (
          <PanelLeftOpen className="size-4 shrink-0 text-accent-400" />
        )}
        <span className="truncate">{label}</span>
      </motion.button>
    );
  }

  return (
    <>
      <motion.aside
        {...(narrow ? gestures.sheet : {})}
        initial={narrow ? { opacity: 0, y: 16 } : { opacity: 0, x: -16 }}
        animate={{ opacity: 1, x: 0, y: 0 }}
        exit={narrow ? { opacity: 0, y: 16 } : { opacity: 0, x: -16 }}
        transition={{ duration: 0.22, ease: 'easeOut' }}
        className={
          narrow
            ? 'glass absolute inset-x-2 bottom-[60px] z-10 flex max-h-[60dvh] flex-col overflow-hidden'
            : `glass absolute top-20 bottom-10 left-4 z-10 flex flex-col overflow-hidden ${wide ? 'w-[440px]' : 'w-[400px]'} max-w-[calc(100vw-2rem)]`
        }
        data-testid="panel"
      >
        {narrow && (
          <button
            type="button"
            {...gestures.grabber}
            aria-label="Hide panel"
            className="flex shrink-0 cursor-grab touch-none justify-center py-3 active:cursor-grabbing"
          >
            <span className="h-1 w-10 rounded-full bg-white/25" />
          </button>
        )}
        {children}
      </motion.aside>
      {!narrow && (
        <motion.button
          type="button"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={() => setCollapsed(true)}
          aria-label="Hide panel"
          className={`glass absolute top-1/2 z-10 grid h-14 w-6 -translate-y-1/2 place-items-center rounded-l-none text-ink-300 hover:text-ink-50 ${wide ? 'left-[456px]' : 'left-[416px]'}`}
        >
          <ChevronLeft className="size-4" />
        </motion.button>
      )}
    </>
  );
}
