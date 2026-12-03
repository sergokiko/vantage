import { useState } from 'react';

import { useDeps } from '@/app/deps';
import { useServerConfig } from '@/app/config/queries';

import { MapCanvas } from './components/MapCanvas';
import { TopBar } from './components/TopBar';
import { Workspace } from './components/Workspace';
import { MapContext } from './MapContext';
import { TooltipProvider } from './ui/Tooltip';
import { useUrlJobSync } from './useUrlJobSync';

/** The page: the 3D map, the top bar, and the job's workspace over the map. */
export function App() {
  const config = useServerConfig();
  const { createMapView } = useDeps();
  const [view] = useState(createMapView);
  const [ready, setReady] = useState(false);
  useUrlJobSync();

  return (
    <TooltipProvider>
      <MapContext.Provider value={{ view, ready }}>
        <div className="relative h-full w-full overflow-hidden bg-ink-950">
          {config.data && <MapCanvas tileset={config.data.tileset} onReady={setReady} />}
          <TopBar config={config.data ?? null} />
          <Workspace />
        </div>
      </MapContext.Provider>
    </TooltipProvider>
  );
}
