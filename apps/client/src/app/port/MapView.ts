import type { Estimate, FlightTrack, GeoPoint, Pose, Region, TilesetConfig } from '@/domain/model';

export interface MapMarker {
  id: string;
  position: GeoPoint;
  label: string;
  tone: 'accent' | 'muted' | 'suggestion';
}

/** Why the 3D map could not load, in terms the UI can explain. */
export class MapLoadError extends Error {
  constructor(
    readonly reason: 'rate_limited' | 'refused' | 'failed',
    message: string,
  ) {
    super(message);
    this.name = 'MapLoadError';
  }
}

/**
 * The 3D map, as the app needs it. Implemented with CesiumJS; a fake implementation
 * backs component tests (WebGL is not available in jsdom).
 */
export interface MapView {
  mount(container: HTMLElement, tileset: TilesetConfig): Promise<void>;
  destroy(): void;
  /** Attribution text the tileset provider requires to be shown. */
  credits(): string[];

  showEstimate(estimate: Estimate | null): void;
  showTrack(track: FlightTrack | null): void;
  setTrackTime(t: number): void;
  showRegions(regions: Region[]): void;
  setMarkers(markers: MapMarker[]): void;

  flyToEstimate(estimate: Estimate): void;
  flyToRegion(region: Region): void;
  /** Frames an area of about `radiusM` around a point, seen from above at an angle. */
  flyToArea(center: GeoPoint, radiusM: number): void;
  flyToTrack(track: FlightTrack): void;
  /** Put the map camera exactly at the photo's pose (letterboxed to the photo's aspect). */
  viewFromPose(pose: Pose): void;
  exitPoseView(): void;

  /** Draws place names, roads and borders over the 3D city (where the tile provider has them). */
  setPlaceLabels(show: boolean): void;

  /** Calls back with the 3D surface point the user clicks; returns a disposer. */
  onSurfaceClick(handler: (point: GeoPoint) => void): () => void;
}
