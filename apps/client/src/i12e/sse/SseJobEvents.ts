import { z } from 'zod';

import type { JobEvents } from '@/app/port/JobEvents';
import type { Job } from '@/domain/model';

/** Validates the parts of a streamed job the UI branches on; the rest is typed by the contract. */
const JobEnvelope = z
  .object({
    id: z.string(),
    status: z.enum(['queued', 'running', 'awaiting_input', 'done', 'failed', 'cancelled']),
    stage: z.string(),
    events: z.array(z.object({ seq: z.number(), kind: z.string(), message: z.string() }).loose()),
  })
  .loose();

const TERMINAL = new Set(['done', 'failed', 'cancelled']);

export class SseJobEvents implements JobEvents {
  constructor(private readonly baseUrl = '') {}

  subscribe(jobId: string, onJob: (job: Job) => void, onError?: (error: Error) => void): () => void {
    const source = new EventSource(`${this.baseUrl}/api/jobs/${encodeURIComponent(jobId)}/events`);
    let closed = false;
    source.addEventListener('job', (event) => {
      const parsed = JobEnvelope.safeParse(JSON.parse((event as MessageEvent<string>).data));
      if (!parsed.success) {
        onError?.(new Error(`malformed job event: ${parsed.error.message}`));
        return;
      }
      const job = parsed.data as unknown as Job;
      onJob(job);
      if (TERMINAL.has(job.status)) {
        closed = true;
        source.close();
      }
    });
    source.onerror = () => {
      if (!closed && source.readyState === EventSource.CLOSED) onError?.(new Error('event stream closed'));
    };
    return () => {
      closed = true;
      source.close();
    };
  }
}
