import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import { isTerminal, type InputAnswer, type Job } from '@/domain/model';

import { useDeps } from '../deps';
import type { LinkJobInput, UploadJobInput } from '../port/JobsApi';

export const jobKey = (id: string) => ['job', id] as const;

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

/** A call that answers with the job's new state, which then replaces the cached one. */
function useJobMutation<Input>(call: (input: Input) => Promise<Job>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: call,
    onSuccess: (job: Job) => client.setQueryData(jobKey(job.id), job),
  });
}

export function useCreateUploadJob(onUploadProgress?: (fraction: number) => void) {
  const { api } = useDeps();
  return useJobMutation((input: UploadJobInput) => api.createUploadJob(input, onUploadProgress));
}

export function useCreateLinkJob() {
  const { api } = useDeps();
  return useJobMutation((input: LinkJobInput) => api.createLinkJob(input));
}

export function useSubmitInput(jobId: string) {
  const { api } = useDeps();
  return useJobMutation((answer: InputAnswer) => api.submitInput(jobId, answer));
}

export function useCancelJob(jobId: string) {
  const { api } = useDeps();
  return useJobMutation(() => api.cancelJob(jobId));
}
