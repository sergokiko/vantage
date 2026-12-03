import { createContext, useContext } from 'react';

import type { MapView } from '@/app/port/MapView';

export interface MapHandle {
  view: MapView;
  ready: boolean;
}

export const MapContext = createContext<MapHandle | null>(null);

export function useMap(): MapHandle {
  const handle = useContext(MapContext);
  if (handle === null) throw new Error('useMap must be used inside <MapStage>');
  return handle;
}
