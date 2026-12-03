import { Info } from 'lucide-react';

import type { ServerConfig } from '@/domain/model';

import { Tooltip } from '../ui/Tooltip';

export function TopBar({ config }: { config: ServerConfig | null }) {
  return (
    <header className="pointer-events-none absolute top-0 right-0 left-0 z-20 flex items-center justify-between p-4">
      <div className="pointer-events-auto flex items-center gap-2.5 rounded-xl bg-ink-900/70 px-3 py-2 backdrop-blur-xl ring-1 ring-white/8">
        <svg viewBox="0 0 32 32" className="size-6" aria-hidden>
          <path d="M16 5l9 16H7z" fill="none" stroke="#5eead4" strokeWidth="2.4" strokeLinejoin="round" />
          <circle cx="16" cy="24" r="2.6" fill="#5eead4" />
        </svg>
        <span className="text-[15px] font-semibold tracking-tight">Vantage</span>
        <span className="hidden text-[13px] text-ink-400 sm:inline">· where was this shot taken?</span>
        {config?.demo && (
          <span className="ml-1 rounded-md bg-hint-400/15 px-1.5 py-0.5 text-[11px] font-semibold tracking-wide text-hint-400 uppercase">
            Demo city
          </span>
        )}
      </div>
      <div className="pointer-events-auto flex items-center gap-2">
        <Tooltip
          content={
            <ol className="list-decimal space-y-1 pl-4">
              <li>Read GPS, gimbal angles and flight logs from the file.</li>
              <li>Otherwise find the area: your hint, the video title, AI place recognition.</li>
              <li>Render the 3D city around it and match it to the image to solve the camera pose.</li>
              <li>Check the altitude against the 3D ground and show how sure we are.</li>
            </ol>
          }
        >
          <button
            type="button"
            className="hidden items-center gap-1.5 rounded-xl bg-ink-900/70 px-3 py-2 text-[13px] text-ink-300 ring-1 ring-white/8 backdrop-blur-xl hover:text-ink-50 md:flex"
          >
            <Info className="size-4" /> How it works
          </button>
        </Tooltip>
      </div>
    </header>
  );
}
