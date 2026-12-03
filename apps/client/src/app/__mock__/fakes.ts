import { vi } from 'vitest';

import type {
  Estimate,
  FlightTrack,
  GeoPoint,
  InputAnswer,
  Job,
  Place,
  Pose,
  Region,
  ServerConfig,
} from '@/domain/model';

import type { JobEvents } from '../port/JobEvents';
import type { JobsApi, LinkJobInput, UploadJobInput } from '../port/JobsApi';
import type { MapMarker, MapView } from '../port/MapView';

export const DEMO_CONFIG: ServerConfig = {
  tileset: { kind: 'url', url: '/api/demo/tileset/tileset.json', googleApiKey: null, ionToken: null },
  aiGeolocation: false,
  aiProvider: null,
  youtube: true,
  maxUploadMb: 1024,
  demo: true,
  placeSearch: false,
  samples: [],
};

/** In-memory backend: scripted responses, records every call. */
export class FakeJobsApi implements JobsApi {
  config: ServerConfig = DEMO_CONFIG;
  next: Job | null = null;
  uploads: UploadJobInput[] = [];
  links: LinkJobInput[] = [];
  answers: { id: string; answer: InputAnswer }[] = [];
  cancels: string[] = [];
  places: Place[] = [];
  searches: string[] = [];
  error: Error | null = null;

  constructor(private jobs = new Map<string, Job>()) {}

  put(job: Job): void {
    this.jobs.set(job.id, job);
  }

  getConfig = vi.fn(() => Promise.resolve(this.config));

  getJob = vi.fn((id: string) => {
    const job = this.jobs.get(id);
    return job ? Promise.resolve(job) : Promise.reject(new Error(`no job ${id}`));
  });

  createUploadJob = vi.fn((input: UploadJobInput) => {
    this.uploads.push(input);
    if (this.error) return Promise.reject(this.error);
    const job = this.next!;
    this.put(job);
    return Promise.resolve(job);
  });

  createLinkJob = vi.fn((input: LinkJobInput) => {
    this.links.push(input);
    const job = this.next!;
    this.put(job);
    return Promise.resolve(job);
  });

  submitInput = vi.fn((id: string, answer: InputAnswer) => {
    this.answers.push({ id, answer });
    if (this.error) return Promise.reject(this.error);
    const job = { ...this.jobs.get(id)!, status: 'queued' as const, pendingInput: null };
    this.put(job);
    return Promise.resolve(job);
  });

  searchPlaces = vi.fn((query: string) => {
    this.searches.push(query);
    return Promise.resolve(this.places);
  });

  cancelJob = vi.fn((id: string) => {
    this.cancels.push(id);
    const job = { ...this.jobs.get(id)!, status: 'cancelled' as const };
    this.put(job);
    return Promise.resolve(job);
  });
}

/** Lets a test push live job updates the way the SSE stream would. */
export class FakeJobEvents implements JobEvents {
  private listeners = new Map<string, (job: Job) => void>();

  subscribe(jobId: string, onJob: (job: Job) => void): () => void {
    this.listeners.set(jobId, onJob);
    return () => this.listeners.delete(jobId);
  }

  emit(job: Job): void {
    this.listeners.get(job.id)?.(job);
  }
}

/** Records what the UI asked the 3D map to do; lets tests "click" the surface. */
export class FakeMapView implements MapView {
  estimate: Estimate | null = null;
  track: FlightTrack | null = null;
  regions: Region[] = [];
  markers: MapMarker[] = [];
  poseView: Pose | null = null;
  flights: string[] = [];
  trackTime = 0;
  placeLabels = false;
  private clickHandlers = new Set<(p: GeoPoint) => void>();

  mount = vi.fn(() => Promise.resolve());
  destroy = vi.fn();
  credits = () => [];
  showEstimate = (e: Estimate | null) => void (this.estimate = e);
  showTrack = (t: FlightTrack | null) => void (this.track = t);
  setTrackTime = (t: number) => void (this.trackTime = t);
  showRegions = (r: Region[]) => void (this.regions = r);
  setMarkers = (m: MapMarker[]) => void (this.markers = m);
  flyToEstimate = () => void this.flights.push('estimate');
  flyToRegion = () => void this.flights.push('region');
  flyToTrack = () => void this.flights.push('track');
  flyToArea = (c: GeoPoint, r: number) => void this.flights.push(`area ${c.lat},${c.lon} ${r}`);
  setPlaceLabels = (show: boolean) => void (this.placeLabels = show);
  viewFromPose = (p: Pose) => void (this.poseView = p);
  exitPoseView = () => void (this.poseView = null);
  onSurfaceClick(handler: (p: GeoPoint) => void): () => void {
    this.clickHandlers.add(handler);
    return () => this.clickHandlers.delete(handler);
  }

  clickSurface(p: GeoPoint): void {
    for (const h of this.clickHandlers) h(p);
  }
}
