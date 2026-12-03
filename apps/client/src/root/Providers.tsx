import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';

import { DepsProvider, type AppDeps } from '@/app/deps';
import { createSessionStore } from '@/app/session/sessionStore';
import { SessionContext } from '@/app/session/useSession';

/** The contexts every screen needs: server data, the app's ports, and the session. */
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
