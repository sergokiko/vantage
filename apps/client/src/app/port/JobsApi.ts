import type { Clip, InputAnswer, Job, Place, ServerConfig } from '@/domain/model';

export interface UploadJobInput {
  file: File;
  sidecar?: File | undefined;
  hint?: string | undefined;
  allowAi: boolean;
  refineGps?: boolean;
  /** Videos: the part to locate. Without it the server asks which flight once the video is in. */
  clip?: Clip | undefined;
}

export interface LinkJobInput {
  url: string;
  hint?: string | undefined;
  allowAi: boolean;
}

/** The backend, as the app needs it. */
export interface JobsApi {
  getConfig(): Promise<ServerConfig>;
  createUploadJob(input: UploadJobInput, onUploadProgress?: (fraction: number) => void): Promise<Job>;
  createLinkJob(input: LinkJobInput): Promise<Job>;
  getJob(id: string): Promise<Job>;
  submitInput(id: string, answer: InputAnswer): Promise<Job>;
  cancelJob(id: string): Promise<Job>;
  /** Places matching a name ("Prague", "Charles Bridge"), best first. */
  searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]>;
}

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}
