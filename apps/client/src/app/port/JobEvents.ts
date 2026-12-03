import type { Job } from '@/domain/model';

/** Live job updates (Server-Sent Events in production). Returns an unsubscribe function. */
export interface JobEvents {
  subscribe(jobId: string, onJob: (job: Job) => void, onError?: (error: Error) => void): () => void;
}
