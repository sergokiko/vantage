import { useEffect, useRef, useState } from 'react';

import { MapLoadError } from '@/app/port/MapView';
import type { TilesetConfig } from '@/domain/model';

import { useMap } from '../MapContext';

export function MapCanvas({
  tileset,
  onReady,
}: {
  tileset: TilesetConfig;
  onReady: (ready: boolean) => void;
}) {
  const { view } = useMap();
  const container = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [problem, setProblem] = useState<string | null>(null);
  const missingKey =
    (tileset.kind === 'google' && !tileset.googleApiKey) ||
    (tileset.kind === 'ion' && !tileset.ionToken) ||
    tileset.kind === 'none';

  useEffect(() => {
    const el = container.current;
    if (!el) return undefined;
    let alive = true;
    view
      .mount(el, tileset)
      .then(() => {
        if (!alive) return;
        setState('ready');
        onReady(true);
      })
      .catch((err: unknown) => {
        console.error('map failed to load', err);
        if (!alive) return;
        setProblem(err instanceof MapLoadError ? err.message : null);
        setState('error');
      });
    return () => {
      alive = false;
      onReady(false);
      view.destroy();
    };
  }, [view, tileset, onReady]);

  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" data-testid="map" />
      {state === 'loading' && (
        <div className="pointer-events-none absolute inset-0 grid place-items-center bg-[radial-gradient(ellipse_at_center,rgb(94_234_212/0.08),transparent_60%)]">
          <div className="text-sm text-ink-400">Loading the 3D world…</div>
        </div>
      )}
      {(state === 'error' || missingKey) && (
        <div className="absolute bottom-6 left-1/2 -translate-x-1/2 rounded-xl bg-bad-400/15 px-4 py-2.5 text-sm text-bad-400 ring-1 ring-bad-400/30">
          {missingKey
            ? 'No 3D tiles configured: set LOCATOR_GOOGLE_MAPS_API_KEY on the server (or run in demo mode).'
            : (problem ??
              'The 3D map could not load. Check the tiles API key and that Map Tiles API is enabled.')}
        </div>
      )}
    </div>
  );
}
