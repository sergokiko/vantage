import { createContext, useContext } from 'react';
import { useStore } from 'zustand';

import type { SessionState, SessionStore } from './sessionStore';

export const SessionContext = createContext<SessionStore | null>(null);

export function useSession<T>(selector: (s: SessionState) => T): T {
  const store = useContext(SessionContext);
  if (store === null) throw new Error('useSession must be used inside a SessionContext provider');
  return useStore(store, selector);
}
