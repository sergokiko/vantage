import createClient from 'openapi-fetch';

import { ApiError, type JobsApi, type LinkJobInput, type UploadJobInput } from '@/app/port/JobsApi';
import type { paths } from '@/domain/contract.gen';
import type { InputAnswer, Job, Place, ServerConfig } from '@/domain/model';

interface ErrorBody {
  code?: string;
  message?: string;
}

/**
 * openapi-fetch's response typing maps tuples (e.g. pixel: [x, y]) to plain arrays;
 * the JSON is identical, so responses are re-typed with the contract's own shapes here.
 */
const asJob = (data: unknown): Job => data as Job;

function toApiError(status: number, body: unknown): ApiError {
  const e = (body ?? {}) as ErrorBody;
  return new ApiError(e.code ?? 'http_error', e.message ?? `Request failed (${status})`, status);
}

/** The backend over HTTP, typed end-to-end by the generated OpenAPI contract. */
export class HttpJobsApi implements JobsApi {
  private readonly client;

  constructor(private readonly baseUrl = '') {
    this.client = createClient<paths>({ baseUrl });
  }

  async getConfig(): Promise<ServerConfig> {
    const { data, error, response } = await this.client.GET('/api/config');
    if (!data) throw toApiError(response.status, error);
    return data;
  }

  async getJob(id: string): Promise<Job> {
    const { data, error, response } = await this.client.GET('/api/jobs/{job_id}', {
      params: { path: { job_id: id } },
    });
    if (!data) throw toApiError(response.status, error);
    return asJob(data);
  }

  async createLinkJob(input: LinkJobInput): Promise<Job> {
    const { data, error, response } = await this.client.POST('/api/jobs/link', {
      body: { url: input.url, hint: input.hint ?? null, allowAi: input.allowAi },
    });
    if (!data) throw toApiError(response.status, error);
    return asJob(data);
  }

  async submitInput(id: string, answer: InputAnswer): Promise<Job> {
    const { data, error, response } = await this.client.POST('/api/jobs/{job_id}/input', {
      params: { path: { job_id: id } },
      body: answer,
    });
    if (!data) throw toApiError(response.status, error);
    return asJob(data);
  }

  async cancelJob(id: string): Promise<Job> {
    const { data, error, response } = await this.client.POST('/api/jobs/{job_id}/cancel', {
      params: { path: { job_id: id } },
    });
    if (!data) throw toApiError(response.status, error);
    return asJob(data);
  }

  async searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]> {
    const { data, error, response } = await this.client.GET('/api/places', {
      params: { query: { q: query, limit: 6 } },
      signal,
    });
    if (!data) throw toApiError(response.status, error);
    return data;
  }

  /** XHR rather than fetch: only XHR reports upload progress, which matters for large videos. */
  createUploadJob(input: UploadJobInput, onUploadProgress?: (fraction: number) => void): Promise<Job> {
    const form = new FormData();
    form.append('file', input.file);
    if (input.sidecar) form.append('sidecar', input.sidecar);
    if (input.hint) form.append('hint', input.hint);
    form.append('allowAi', String(input.allowAi));
    form.append('refineGps', String(input.refineGps ?? false));
    if (input.clip) {
      form.append('clipStart', String(input.clip.startS));
      if (input.clip.endS != null) form.append('clipEnd', String(input.clip.endS));
    }
    return new Promise<Job>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${this.baseUrl}/api/jobs`);
      xhr.responseType = 'json';
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onUploadProgress?.(e.loaded / e.total);
      };
      xhr.onload = () => {
        if (xhr.status === 201) resolve(xhr.response as Job);
        else reject(toApiError(xhr.status, xhr.response));
      };
      xhr.onerror = () => reject(new ApiError('network_error', 'Could not reach the server', 0));
      xhr.send(form);
    });
  }
}
