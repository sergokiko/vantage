import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';

import { DepsProvider, type AppDeps } from '@/app/deps';
import { createSessionStore } from '@/app/session/sessionStore';
import { SessionContext } from '@/app/session/useSession';
import { LazyCesiumMapView } from '@/i12e/cesium/LazyCesiumMapView';
import { HttpJobsApi } from '@/i12e/http/HttpJobsApi';
import { SseJobEvents } from '@/i12e/sse/SseJobEvents';
import { App } from '@/view/App';

/** Composition root: the one place that picks adapters for the app's ports. */
export function createDeps(baseUrl = ''): AppDeps {
  return {
    api: new HttpJobsApi(baseUrl),
    events: new SseJobEvents(baseUrl),
    createMapView: () => new LazyCesiumMapView(),
  };
}

export function Providers({ deps, children }: { deps: AppDeps; children: ReactNode }) {
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }),
  );
  const [session] = useState(createSessionStore);
  return (
    <QueryClientProvider client={queryClient}>
      <DepsProvider deps={deps}>
        <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
      </DepsProvider>
    </QueryClientProvider>
  );
}

export function AppRoot() {
  const [deps] = useState(() => createDeps());
  return (
    <Providers deps={deps}>
      <App />
    </Providers>
  );
}
