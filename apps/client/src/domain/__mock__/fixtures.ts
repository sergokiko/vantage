import type { Estimate, FlightTrack, Job, JobEvent, Pose } from '../model';

export function makePose(overrides: Partial<Pose> = {}): Pose {
  return {
    position: { lat: 48.2, lon: 16.37, height: 350 },
    ecef: [4089000, 1201000, 4736000],
    direction: [0, 1, 0],
    up: [0, 0, 1],
    heading: 36,
    pitch: -28,
    roll: 0,
    hfov: 73.7,
    vfov: 57.7,
    imageWidth: 4000,
    imageHeight: 3000,
    ...overrides,
  };
}

export function makeEstimate(overrides: Partial<Estimate> = {}): Estimate {
  return {
    pose: makePose(),
    provenance: 'gps_metadata',
    confidence: { level: 'high', label: 'from GPS metadata', reasons: [] },
    altitude: { ellipsoidM: 350, mslM: 305.4, groundM: 171, aglM: 179 },
    quality: null,
    lookAt: null,
    t: null,
    ...overrides,
  };
}

export function makeTrack(n = 5, dt = 1): FlightTrack {
  const samples = Array.from({ length: n }, (_, i) =>
    makeEstimate({
      t: i * dt,
      provenance: 'telemetry',
      pose: makePose({
        ecef: [4089000 + i * 10, 1201000, 4736000],
        position: { lat: 48.2, lon: 16.37 + i * 0.0001, height: 350 + i },
        heading: 90,
        direction: [1, 0, 0],
      }),
    }),
  );
  return { samples, breaks: [], durationS: (n - 1) * dt, lengthM: (n - 1) * 10 };
}

let seq = 0;
export function makeEvent(overrides: Partial<JobEvent> = {}): JobEvent {
  seq += 1;
  return {
    seq,
    at: '2026-11-30T12:00:00Z',
    stage: 'metadata',
    kind: 'progress',
    message: 'working',
    data: {},
    ...overrides,
  };
}

export function makeJob(overrides: Partial<Job> = {}): Job {
  return {
    id: 'job_0123456789abcdef',
    status: 'running',
    stage: 'metadata',
    createdAt: '2026-11-30T12:00:00Z',
    updatedAt: '2026-11-30T12:00:01Z',
    media: {
      id: 'med_0123456789abcdef',
      kind: 'photo',
      filename: 'DJI_0001.JPG',
      url: '/api/media/med_0123456789abcdef',
    },
    sourceUrl: null,
    hint: null,
    allowAi: true,
    clip: null,
    capture: null,
    pendingInput: null,
    result: null,
    error: null,
    events: [],
    artifacts: {},
    ...overrides,
  };
}
