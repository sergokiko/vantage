import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import { isTerminal, type InputAnswer, type Job } from '@/domain/model';

import { useDeps } from '../deps';
import type { LinkJobInput, UploadJobInput } from '../port/JobsApi';

export const jobKey = (id: string) => ['job', id] as const;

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

export function useServerConfig() {
  const { api } = useDeps();
  return useQuery({ queryKey: ['config'], queryFn: () => api.getConfig(), staleTime: Infinity });
}

/** A job, kept live by the event stream; falls back to polling if the stream drops. */
export function useJob(id: string | null) {
  const { api, events } = useDeps();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: jobKey(id ?? ''),
    queryFn: () => api.getJob(id!),
    enabled: id !== null,
  });
  useEffect(() => {
    if (id === null) return undefined;
    let fallback: ReturnType<typeof setInterval> | undefined;
    const stop = events.subscribe(
      id,
      (job) => {
        client.setQueryData(jobKey(id), job);
        if (isTerminal(job.status) && fallback) clearInterval(fallback);
      },
      () => {
        // The stream broke (proxy, network); poll until the job settles.
        fallback ??= setInterval(() => void client.invalidateQueries({ queryKey: jobKey(id) }), 1500);
      },
    );
    return () => {
      stop();
      if (fallback) clearInterval(fallback);
    };
  }, [id, events, client]);
  return query;
}

export function useCreateUploadJob(onUploadProgress?: (fraction: number) => void) {
  const { api } = useDeps();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: UploadJobInput) => api.createUploadJob(input, onUploadProgress),
    onSuccess: (job: Job) => client.setQueryData(jobKey(job.id), job),
  });
}

export function useCreateLinkJob() {
  const { api } = useDeps();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: LinkJobInput) => api.createLinkJob(input),
    onSuccess: (job: Job) => client.setQueryData(jobKey(job.id), job),
  });
}

export function useSubmitInput(jobId: string) {
  const { api } = useDeps();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (answer: InputAnswer) => api.submitInput(jobId, answer),
    onSuccess: (job: Job) => client.setQueryData(jobKey(job.id), job),
  });
}

export function useCancelJob(jobId: string) {
  const { api } = useDeps();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.cancelJob(jobId),
    onSuccess: (job: Job) => client.setQueryData(jobKey(job.id), job),
  });
}
