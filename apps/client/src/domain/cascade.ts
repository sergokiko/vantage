/** How the detection cascade is presented: stage order, names, and what a job's events mean. */
import type { ConfidenceLevel, Job, JobEvent } from './model';

export type StageId = 'ingest' | 'metadata' | 'coarse' | 'fine' | 'track' | 'verify';
export type StageState = 'pending' | 'active' | 'done' | 'skipped' | 'waiting' | 'failed';

export interface StageView {
  id: StageId;
  title: string;
  description: string;
  state: StageState;
  events: JobEvent[];
}

const STAGES: Record<StageId, { title: string; description: string }> = {
  ingest: { title: 'Fetch video', description: 'Download the linked video and read its title' },
  metadata: { title: 'Read metadata', description: 'GPS, gimbal angles and flight logs in the file' },
  coarse: { title: 'Find the area', description: 'Which city or landmark is this?' },
  fine: { title: 'Match to 3D', description: 'Align the image with the photorealistic 3D city' },
  track: { title: 'Track the flight', description: 'Follow the camera from frame to frame' },
  verify: { title: 'Verify', description: 'Check altitude against the 3D ground' },
};

/**
 * The stages this job goes through: the canonical path, minus stages it jumped over
 * (e.g. a photo with GPS goes metadata → verify, skipping the visual search).
 */
export function stagePlan(job: Job): StageId[] {
  const isVideo = job.media?.kind === 'video' || job.sourceUrl != null;
  const canonical: StageId[] = [
    ...(job.sourceUrl != null ? (['ingest'] as const) : []),
    'metadata',
    'coarse',
    isVideo ? 'track' : 'fine',
    'verify',
  ];
  const visited = new Set(job.events.map((e) => e.stage as StageId));
  visited.add(job.stage as StageId);
  const furthest = Math.max(...canonical.map((s, i) => (visited.has(s) ? i : -1)));
  return canonical.filter((s, i) => visited.has(s) || i > furthest);
}

export function stageViews(job: Job): StageView[] {
  const plan = stagePlan(job);
  const current = job.stage as StageId;
  const currentIndex = plan.indexOf(current);
  return plan.map((id, i) => {
    const events = job.events.filter((e) => e.stage === id && e.kind !== 'started');
    let state: StageState = 'pending';
    if (job.status === 'done') state = job.events.some((e) => e.stage === id) ? 'done' : 'skipped';
    else if (i < currentIndex) state = job.events.some((e) => e.stage === id) ? 'done' : 'skipped';
    else if (i === currentIndex) {
      if (job.status === 'awaiting_input') state = 'waiting';
      else if (job.status === 'failed' || job.status === 'cancelled') state = 'failed';
      else if (job.status === 'running') state = 'active';
    }
    return { id, ...STAGES[id], state, events };
  });
}

/** A line of a stage in the timeline; `key` stays the same while a run of progress updates goes on. */
export interface StageLine {
  key: string;
  event: JobEvent;
}

/**
 * The few lines a stage shows: its last `max` events, progress only while it runs, and of a run of
 * progress updates ("downloading the video: 45%", "47%"...) only the latest - the bar shows the rest.
 * A run keeps one key (its first update's), so the line updates in place instead of fading in anew.
 */
export function shownLines(view: StageView, max = 3): StageLine[] {
  const visible = view.events.filter(
    (e) => e.kind !== 'asked' && (e.kind !== 'progress' || view.state === 'active'),
  );
  const lines: StageLine[] = [];
  let runStart: number | null = null;
  visible.forEach((e, i) => {
    if (e.kind !== 'progress') {
      runStart = null;
      lines.push({ key: String(e.seq), event: e });
      return;
    }
    runStart ??= e.seq;
    if (visible[i + 1]?.kind !== 'progress') lines.push({ key: `run-${runStart}`, event: e });
  });
  return lines.slice(-max);
}

export function shownEvents(view: StageView, max = 3): JobEvent[] {
  return shownLines(view, max).map((l) => l.event);
}

/** Overall progress 0..1 for a slim progress bar. */
export function progressOf(job: Job): number {
  if (job.status === 'done') return 1;
  const views = stageViews(job);
  const done = views.filter((v) => v.state === 'done' || v.state === 'skipped').length;
  const active = views.find((v) => v.state === 'active');
  const lastFraction = active?.events.findLast((e) => typeof e.data['fraction'] === 'number')?.data[
    'fraction'
  ];
  const partial = typeof lastFraction === 'number' ? lastFraction : 0.15;
  return Math.min(0.98, (done + (active ? partial : 0)) / Math.max(1, views.length));
}

export const CONFIDENCE_STYLE: Record<ConfidenceLevel, { label: string; tone: 'good' | 'ok' | 'weak' }> = {
  high: { label: 'High confidence', tone: 'good' },
  medium: { label: 'Medium confidence', tone: 'ok' },
  low: { label: 'Low confidence', tone: 'weak' },
};

export const PROVENANCE_LABEL: Record<string, string> = {
  gps_metadata: 'From GPS metadata',
  gps_visual_refined: 'GPS + visual refinement',
  telemetry: 'From flight telemetry',
  auto_matched: 'Found automatically',
  user_assisted: 'User-assisted',
  tracked: 'Tracked',
  interpolated: 'Interpolated',
};
