import type { MapMarker, MapView } from '@/app/port/MapView';
import type { Estimate, FlightTrack, GeoPoint, Pose, Region, TilesetConfig } from '@/domain/model';

/**
 * Loads Cesium (a multi-megabyte chunk) only when the map mounts. Calls made before
 * it is ready are dropped: the view re-applies state once mounting completes.
 */
export class LazyCesiumMapView implements MapView {
  private inner: MapView | null = null;
  private generation = 0;

  async mount(container: HTMLElement, tileset: TilesetConfig): Promise<void> {
    const generation = ++this.generation;
    const { CesiumMapView } = await import('./CesiumMapView');
    const view = new CesiumMapView();
    await view.mount(container, tileset);
    if (generation !== this.generation) {
      view.destroy(); // destroyed (or re-mounted) while loading, e.g. React StrictMode's double effect
      return;
    }
    this.inner = view;
  }

  destroy(): void {
    this.generation++;
    this.inner?.destroy();
    this.inner = null;
  }

  get mounted(): boolean {
    return this.inner !== null;
  }

  credits(): string[] {
    return this.inner?.credits() ?? [];
  }
  showEstimate(e: Estimate | null): void {
    this.inner?.showEstimate(e);
  }
  showTrack(t: FlightTrack | null): void {
    this.inner?.showTrack(t);
  }
  setTrackTime(t: number): void {
    this.inner?.setTrackTime(t);
  }
  showRegions(r: Region[]): void {
    this.inner?.showRegions(r);
  }
  setMarkers(m: MapMarker[]): void {
    this.inner?.setMarkers(m);
  }
  flyToEstimate(e: Estimate): void {
    this.inner?.flyToEstimate(e);
  }
  flyToRegion(r: Region): void {
    this.inner?.flyToRegion(r);
  }
  flyToArea(center: GeoPoint, radiusM: number): void {
    this.inner?.flyToArea(center, radiusM);
  }
  setPlaceLabels(show: boolean): void {
    this.inner?.setPlaceLabels(show);
  }
  flyToTrack(t: FlightTrack): void {
    this.inner?.flyToTrack(t);
  }
  viewFromPose(p: Pose): void {
    this.inner?.viewFromPose(p);
  }
  exitPoseView(): void {
    this.inner?.exitPoseView();
  }
  onSurfaceClick(handler: (point: GeoPoint) => void): () => void {
    return this.inner?.onSurfaceClick(handler) ?? (() => undefined);
  }
}
