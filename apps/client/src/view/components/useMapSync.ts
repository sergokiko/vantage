import { useEffect, useRef } from 'react';

import { useSession } from '@/app/session/useSession';
import type { Job, Region } from '@/domain/model';
import { takeNear } from '@/domain/track';

import { useMap } from '../MapContext';

const NO_REGIONS: Region[] = [];

/** Mirrors the job's state onto the 3D map: candidate regions, the solved pose, the flight track. */
export function useMapSync(job: Job | null) {
  const { view, ready } = useMap();
  const droneView = useSession((s) => s.droneView);
  const playbackTime = useSession((s) => s.playbackTime);
  const flownTo = useRef<string | null>(null);

  const photo = job?.result?.photo ?? null;
  const track = job?.result?.track ?? null;
  const regions =
    job?.status === 'awaiting_input' && job.pendingInput?.kind === 'choose_region'
      ? job.pendingInput.candidates
      : NO_REGIONS;

  useEffect(() => {
    if (!ready) return;
    view.showEstimate(photo);
    view.showTrack(track);
  }, [ready, view, photo, track]);

  useEffect(() => {
    if (!ready) return;
    view.showRegions(regions);
    const first = regions[0];
    if (first && flownTo.current !== `regions:${job?.id ?? ''}`) {
      flownTo.current = `regions:${job?.id ?? ''}`;
      view.flyToRegion(first);
    }
  }, [ready, view, regions, job?.id]);

  // Fly to the answer once, when it arrives.
  useEffect(() => {
    if (!ready || !job || job.status !== 'done') return;
    if (flownTo.current === job.id) return;
    flownTo.current = job.id;
    if (photo) view.flyToEstimate(photo);
    else if (track) view.flyToTrack(takeNear(track, track.samples[0]?.t ?? 0)); // where playback starts
  }, [ready, view, job, photo, track]);

  useEffect(() => {
    if (!ready || !photo) return;
    if (droneView) view.viewFromPose(photo.pose);
    else view.exitPoseView();
  }, [ready, view, droneView, photo]);

  useEffect(() => {
    if (ready && track) view.setTrackTime(playbackTime);
  }, [ready, view, track, playbackTime]);
}
