import { useQuery } from '@tanstack/react-query';

import { useDeps } from '../deps';

/** Places matching what the user typed; nothing is asked for under 2 characters. */
export function useSearchPlaces(query: string) {
  const { api } = useDeps();
  return useQuery({
    queryKey: ['places', query],
    queryFn: ({ signal }) => api.searchPlaces(query, signal),
    enabled: query.length >= 2,
    staleTime: 10 * 60_000,
    retry: false,
  });
}
