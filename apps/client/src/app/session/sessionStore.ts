import { createStore } from 'zustand/vanilla';

import { wholeVideo, type Span } from '@/domain/clip';
import type { GeoPoint } from '@/domain/model';

export interface PendingPair {
  pixel: [number, number] | null;
  world: GeoPoint | null;
}

/** A video picked for upload, before it is sent: which part of it to locate. */
export interface VideoDraft {
  url: string;
  duration: number | null;
  span: Span | null;
}

export interface SessionState {
  jobId: string | null;
  videoDraft: VideoDraft | null;
  localPreviewUrl: string | null;
  /** Known true camera position (demo samples), to show the real error. */
  groundTruth: GeoPoint | null;
  /** The photo is overlaid on the 3D map at the solved pose. */
  droneView: boolean;
  /** The side panel (a bottom sheet on phones) is folded away to see the map. */
  panelCollapsed: boolean;
  overlayOpacity: number;
  pickingPin: boolean;
  pairs: PendingPair[];
  activePair: number;
  playbackTime: number;
  showDebug: boolean;

  startJob(jobId: string, localPreviewUrl: string | null, groundTruth?: GeoPoint | null): void;
  reset(): void;
  /** A local video to trim before upload (an object URL; the previous one is released), or none. */
  setVideoDraft(url: string | null): void;
  /** The draft video's length is known: the whole video is selected to begin with. */
  setDraftDuration(duration: number): void;
  setDraftSpan(span: Span): void;
  setDroneView(on: boolean): void;
  setPanelCollapsed(collapsed: boolean): void;
  setOverlayOpacity(v: number): void;
  setPickingPin(on: boolean): void;
  setPlaybackTime(t: number): void;
  setShowDebug(on: boolean): void;
  // point pairing
  setPairPixel(pixel: [number, number]): void;
  setPairWorld(world: GeoPoint): void;
  addPair(pair: PendingPair): void;
  removePair(index: number): void;
  selectPair(index: number): void;
  clearPairs(): void;
}

const EMPTY_PAIR: PendingPair = { pixel: null, world: null };

export function createSessionStore() {
  return createStore<SessionState>()((set, get) => {
    const dropDraft = (keep: string | null = null) => {
      const draft = get().videoDraft;
      if (draft && draft.url !== keep) URL.revokeObjectURL(draft.url);
    };
    return {
      jobId: null,
      videoDraft: null,
      localPreviewUrl: null,
      panelCollapsed: false,
      groundTruth: null,
      droneView: false,
      overlayOpacity: 0.6,
      pickingPin: false,
      pairs: [],
      activePair: 0,
      playbackTime: 0,
      showDebug: false,

      startJob: (jobId, localPreviewUrl, groundTruth = null) => {
        const old = get().localPreviewUrl;
        if (old && old !== localPreviewUrl) URL.revokeObjectURL(old);
        dropDraft(localPreviewUrl);
        set({
          jobId,
          videoDraft: null,
          localPreviewUrl,
          groundTruth,
          droneView: false,
          pickingPin: false,
          pairs: [],
          activePair: 0,
          playbackTime: 0,
          showDebug: false,
        });
      },
      reset: () => {
        const old = get().localPreviewUrl;
        if (old) URL.revokeObjectURL(old);
        dropDraft();
        set({
          jobId: null,
          videoDraft: null,
          localPreviewUrl: null,
          groundTruth: null,
          droneView: false,
          pickingPin: false,
          pairs: [],
          activePair: 0,
          showDebug: false,
        });
      },
      setVideoDraft: (url) => {
        dropDraft(url);
        set({ videoDraft: url ? { url, duration: null, span: null } : null });
      },
      setDraftDuration: (duration) =>
        set((s) =>
          s.videoDraft
            ? { videoDraft: { ...s.videoDraft, duration, span: s.videoDraft.span ?? wholeVideo(duration) } }
            : {},
        ),
      setDraftSpan: (span) => set((s) => (s.videoDraft ? { videoDraft: { ...s.videoDraft, span } } : {})),
      setDroneView: (droneView) => set({ droneView }),
      setPanelCollapsed: (panelCollapsed) => set({ panelCollapsed }),
      setOverlayOpacity: (overlayOpacity) =>
        set({ overlayOpacity: Math.min(1, Math.max(0, overlayOpacity)) }),
      setPickingPin: (pickingPin) => set({ pickingPin }),
      setPlaybackTime: (playbackTime) => set({ playbackTime }),
      setShowDebug: (showDebug) => set({ showDebug }),

      setPairPixel: (pixel) => set((s) => placePoint(s, { pixel })),
      setPairWorld: (world) => set((s) => placePoint(s, { world })),
      addPair: (pair) =>
        set((s) => ({
          pairs: [...s.pairs.filter((p) => p.pixel || p.world), pair],
          activePair: s.pairs.length + 1,
        })),
      removePair: (index) =>
        set((s) => {
          const pairs = s.pairs.filter((_, i) => i !== index);
          return { pairs, activePair: Math.min(s.activePair, pairs.length) };
        }),
      selectPair: (activePair) => set({ activePair }),
      clearPairs: () => set({ pairs: [], activePair: 0 }),
    };
  });
}

type Pairing = Pick<SessionState, 'pairs' | 'activePair'>;

/**
 * Puts a photo point or a map point on the active pair. Once that pair has both, whichever was
 * clicked first, the next click starts a new pair.
 */
function placePoint({ pairs, activePair }: Pairing, point: Partial<PendingPair>): Pairing {
  const next = [...pairs];
  while (next.length <= activePair) next.push({ ...EMPTY_PAIR });
  const pair = { ...next[activePair]!, ...point };
  next[activePair] = pair;
  return { pairs: next, activePair: pair.pixel && pair.world ? next.length : activePair };
}

export function completePairs(pairs: PendingPair[]): { pixel: [number, number]; world: GeoPoint }[] {
  return pairs.flatMap((p) => (p.pixel && p.world ? [{ pixel: p.pixel, world: p.world }] : []));
}

export type SessionStore = ReturnType<typeof createSessionStore>;
