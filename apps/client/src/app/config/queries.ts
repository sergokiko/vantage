import { useQuery } from '@tanstack/react-query';

import { useDeps } from '../deps';

/** What this server offers (tile source, AI, YouTube, upload limit); it does not change while open. */
export function useServerConfig() {
  const { api } = useDeps();
  return useQuery({ queryKey: ['config'], queryFn: () => api.getConfig(), staleTime: Infinity });
}
