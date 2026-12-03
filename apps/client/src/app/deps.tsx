import { createContext, useContext, type ReactNode } from 'react';

import type { JobEvents } from './port/JobEvents';
import type { JobsApi } from './port/JobsApi';
import type { MapView } from './port/MapView';

/** Ports the UI depends on; the composition root (src/root) provides adapters. */
export interface AppDeps {
  api: JobsApi;
  events: JobEvents;
  createMapView: () => MapView;
}

const DepsContext = createContext<AppDeps | null>(null);

export function DepsProvider({ deps, children }: { deps: AppDeps; children: ReactNode }) {
  return <DepsContext.Provider value={deps}>{children}</DepsContext.Provider>;
}

export function useDeps(): AppDeps {
  const deps = useContext(DepsContext);
  if (deps === null) throw new Error('useDeps must be used inside <DepsProvider>');
  return deps;
}
