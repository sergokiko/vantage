/**
 * MapView on CesiumJS. Loaded lazily (Cesium is several MB) and only in the browser.
 *
 * Renders on demand (`requestRenderMode`) so the GPU idles when nothing moves, and
 * drives the camera with ECEF direction/up vectors straight from the server.
 */
import {
  ArcType,
  BoundingSphere,
  Cartesian2,
  Cartesian3,
  Cartographic,
  Cesium3DTileset,
  Color,
  ColorMaterialProperty,
  ConstantPositionProperty,
  createGooglePhotorealistic3DTileset,
  type Entity,
  Google2DImageryProvider,
  HeadingPitchRange,
  HorizontalOrigin,
  ImageryLayer,
  type ImageryProvider,
  Ion,
  LabelGraphics,
  LabelStyle,
  Math as CMath,
  PerspectiveFrustum,
  PolygonHierarchy,
  PolylineDashMaterialProperty,
  PolylineGlowMaterialProperty,
  ScreenSpaceEventHandler,
  ScreenSpaceEventType,
  VerticalOrigin,
  Viewer,
} from 'cesium';
import 'cesium/Build/Cesium/Widgets/widgets.css';

import { MapLoadError, type MapMarker, type MapView } from '@/app/port/MapView';
import { fitDroneView, frustumCorners } from '@/domain/camera';
import type { Estimate, FlightTrack, GeoPoint, Pose, Region, TilesetConfig } from '@/domain/model';
import { poseAt, takes } from '@/domain/track';

const ACCENT = Color.fromCssColorString('#5eead4');
const CONFIDENCE_COLOR = {
  high: Color.fromCssColorString('#5eead4'),
  medium: Color.fromCssColorString('#fbbf24'),
  low: Color.fromCssColorString('#f87171'),
} as const;
const UNKNOWN_COLOR = Color.fromCssColorString('#94a3b8').withAlpha(0.6);
const GOOGLE_ION_ASSET = 2275207;
const GOOGLE_2D_ION_ASSET = '3830184'; // Google Maps 2D; asked for as a transparent roadmap overlay

/**
 * Google allows only so many 3D Tiles sessions per minute (HTTP 429), and its servers
 * sometimes fail transiently. A few reloads in a row hit the quota, so loading waits it out
 * (about a minute in all) instead of showing an empty globe.
 */
const RETRY_DELAYS_MS = [3_000, 8_000, 15_000, 30_000];

function statusOf(err: unknown): number | undefined {
  const status = (err as { statusCode?: unknown } | null)?.statusCode;
  return typeof status === 'number' ? status : undefined;
}

function toLoadError(err: unknown): MapLoadError {
  const status = statusOf(err);
  if (status === 429) {
    return new MapLoadError(
      'rate_limited',
      "Google's 3D tiles are rate-limited right now (too many map sessions this minute). Wait a minute and reload.",
    );
  }
  if (status === 401 || status === 403) {
    return new MapLoadError(
      'refused',
      'The 3D tiles key or token was refused. Check it, and that the Map Tiles API is enabled.',
    );
  }
  return new MapLoadError('failed', 'The 3D map could not load. Check the connection and reload.');
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Geocoded places have no height, and cities lie up to ~4 km above the ellipsoid. */
const SAFE_APPROACH_RADIUS_M = 2_000; // framed from ~5 km up: above any city
const SURFACE_SAMPLE_TIMEOUT_MS = 6_000;

const toCartesian = (v: readonly [number, number, number]) => new Cartesian3(v[0], v[1], v[2]);

export class CesiumMapView implements MapView {
  private viewer: Viewer | null = null;
  private estimateEntities: Entity[] = [];
  private trackEntities: Entity[] = [];
  private regionEntities: Entity[] = [];
  private markerEntities: Entity[] = [];
  private track: FlightTrack | null = null;
  private trackDrone: { point: Entity; frustum: Entity[] } | null = null;
  private savedFov: number | null = null;
  private tileset: Cesium3DTileset | null = null;
  private tilesetConfig: TilesetConfig | null = null;
  private labels: ImageryLayer | null = null;
  private labelsWanted = false;
  private labelsLoading = false;
  private flight = 0;

  async mount(container: HTMLElement, tileset: TilesetConfig): Promise<void> {
    const viewer = new Viewer(container, {
      baseLayer: false,
      animation: false,
      timeline: false,
      baseLayerPicker: false,
      geocoder: false,
      homeButton: false,
      sceneModePicker: false,
      navigationHelpButton: false,
      fullscreenButton: false,
      infoBox: false,
      selectionIndicator: false,
      requestRenderMode: true,
      maximumRenderTimeChange: Infinity,
      msaaSamples: 4,
    });
    this.viewer = viewer;
    const scene = viewer.scene;
    scene.globe.baseColor = Color.fromCssColorString('#0b1220');
    scene.backgroundColor = Color.fromCssColorString('#05080f');
    if (scene.skyAtmosphere) scene.skyAtmosphere.show = true;
    viewer.cesiumWidget.creditContainer.classList.add('map-credits');

    const loaded = await this.loadTilesetPatiently(tileset);
    if (loaded) {
      this.tileset = loaded;
      this.tilesetConfig = tileset;
      scene.primitives.add(loaded);
      if (tileset.kind === 'google' || tileset.kind === 'ion') scene.globe.show = false; // terrain is in the tiles
      if (tileset.kind === 'url') await viewer.zoomTo(loaded, new HeadingPitchRange(0.6, -0.45, 1400));
      else this.flyHome();
    }
    scene.requestRender();
  }

  private async loadTilesetPatiently(cfg: TilesetConfig): Promise<Cesium3DTileset | null> {
    for (let attempt = 0; ; attempt++) {
      try {
        return await this.loadTileset(cfg);
      } catch (err) {
        const status = statusOf(err);
        const transient = status === 429 || (status !== undefined && status >= 500);
        const delay = RETRY_DELAYS_MS[attempt];
        if (!transient || delay === undefined) throw toLoadError(err);
        console.warn(`3D tiles unavailable (HTTP ${status}); retrying in ${delay / 1000} s`);
        await sleep(delay);
        if (!this.viewer) throw toLoadError(err); // destroyed while waiting
      }
    }
  }

  private async loadTileset(cfg: TilesetConfig): Promise<Cesium3DTileset | null> {
    const options = { showCreditsOnScreen: true, maximumScreenSpaceError: 8 };
    switch (cfg.kind) {
      case 'google':
        if (!cfg.googleApiKey) return null;
        return createGooglePhotorealistic3DTileset(
          { key: cfg.googleApiKey, onlyUsingWithGoogleGeocoder: true },
          options,
        );
      case 'ion':
        if (!cfg.ionToken) return null;
        Ion.defaultAccessToken = cfg.ionToken;
        return Cesium3DTileset.fromIonAssetId(GOOGLE_ION_ASSET, options);
      case 'url':
        return cfg.url ? Cesium3DTileset.fromUrl(cfg.url, options) : null;
      default:
        return null;
    }
  }

  /**
   * Photorealistic tiles carry no names, so a city is hard to find on them. Google's roadmap
   * overlay (place names, roads, borders; transparent elsewhere) is draped over the 3D tiles
   * while it is wanted. Loaded on first use; the synthetic demo city has none.
   */
  setPlaceLabels(show: boolean): void {
    this.labelsWanted = show;
    if (this.labels) {
      this.labels.show = show;
      this.render();
    } else if (show && !this.labelsLoading) {
      void this.loadLabels();
    }
  }

  private async loadLabels(): Promise<void> {
    const tileset = this.tileset;
    const cfg = this.tilesetConfig;
    if (!tileset || !cfg) return;
    this.labelsLoading = true;
    try {
      const overlay = { overlayLayerType: 'layerRoadmap' as const, language: navigator.language || 'en' };
      let provider: Google2DImageryProvider | null = null;
      if (cfg.kind === 'ion' && cfg.ionToken) {
        provider = await Google2DImageryProvider.fromIonAssetId({ assetId: GOOGLE_2D_ION_ASSET, ...overlay });
      } else if (cfg.kind === 'google' && cfg.googleApiKey) {
        provider = await Google2DImageryProvider.fromUrl({ key: cfg.googleApiKey, ...overlay });
      }
      if (!provider || this.tileset !== tileset) return;
      // Cesium's typings disagree with themselves (getTileCredits may return undefined); the class works as a provider.
      this.labels = new ImageryLayer(provider as unknown as ImageryProvider);
      this.labels.show = this.labelsWanted;
      tileset.imageryLayers.add(this.labels);
      this.render();
    } catch (err) {
      console.warn('place names are unavailable on this map', err); // the map works without them
    } finally {
      this.labelsLoading = false;
    }
  }

  private flyHome(): void {
    this.viewer?.camera.setView({ destination: Cartesian3.fromDegrees(10, 35, 18_000_000) });
  }

  destroy(): void {
    this.viewer?.destroy();
    this.viewer = null;
    this.tileset = null;
    this.labels = null;
  }

  credits(): string[] {
    return [];
  }

  private get v(): Viewer {
    if (!this.viewer) throw new Error('map is not mounted');
    return this.viewer;
  }

  private render(): void {
    this.viewer?.scene.requestRender();
  }

  private clear(list: Entity[]): void {
    for (const e of list) this.viewer?.entities.remove(e);
    list.length = 0;
  }

  // ------------------------------------------------------------------ drone & frustum
  private droneEntities(
    pose: Pose,
    estimate: Estimate | null,
    color: Color,
  ): { point: Entity; frustum: Entity[] } {
    const entities = this.v.entities;
    const apex = toCartesian(pose.ecef);
    const reach = estimate?.lookAt
      ? Math.min(
          400,
          Cartesian3.distance(
            apex,
            Cartesian3.fromDegrees(estimate.lookAt.lon, estimate.lookAt.lat, estimate.lookAt.height),
          ) * 0.35,
        )
      : 60;
    const corners = frustumCorners(pose, Math.max(25, reach)).map(toCartesian);
    const frustum: Entity[] = [
      ...corners.map((c) =>
        entities.add({
          polyline: {
            positions: [apex, c],
            width: 1.5,
            material: color.withAlpha(0.9),
            arcType: ArcType.NONE,
          },
        }),
      ),
      entities.add({
        polyline: { positions: [...corners, corners[0]!], width: 2, material: color, arcType: ArcType.NONE },
      }),
      entities.add({
        polygon: {
          hierarchy: new PolygonHierarchy(corners),
          perPositionHeight: true,
          material: new ColorMaterialProperty(color.withAlpha(0.18)),
        },
      }),
    ];
    const point = entities.add({
      position: new ConstantPositionProperty(apex),
      point: {
        pixelSize: 13,
        color: Color.WHITE,
        outlineColor: color,
        outlineWidth: 3,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
    });
    return { point, frustum };
  }

  showEstimate(estimate: Estimate | null): void {
    this.clear(this.estimateEntities);
    if (!estimate) return this.render();
    const color = CONFIDENCE_COLOR[estimate.confidence.level];
    const { point, frustum } = this.droneEntities(estimate.pose, estimate, color);
    point.label = new LabelGraphics({
      text: `${(estimate.altitude?.aglM ?? estimate.pose.position.height).toFixed(0)} m above ground`,
      font: '600 13px Inter, system-ui, sans-serif',
      fillColor: Color.WHITE,
      outlineColor: Color.BLACK.withAlpha(0.7),
      outlineWidth: 3,
      style: LabelStyle.FILL_AND_OUTLINE,
      pixelOffset: new Cartesian2(0, -22),
      verticalOrigin: VerticalOrigin.BOTTOM,
      horizontalOrigin: HorizontalOrigin.CENTER,
      disableDepthTestDistance: Number.POSITIVE_INFINITY,
    });
    this.estimateEntities.push(point, ...frustum);
    const ground = estimate.altitude?.groundM;
    if (ground != null) {
      const p = estimate.pose.position;
      this.estimateEntities.push(
        this.v.entities.add({
          polyline: {
            positions: [
              Cartesian3.fromDegrees(p.lon, p.lat, p.height),
              Cartesian3.fromDegrees(p.lon, p.lat, ground),
            ],
            width: 2,
            material: new PolylineDashMaterialProperty({ color: Color.WHITE.withAlpha(0.7), dashLength: 10 }),
            arcType: ArcType.NONE,
          },
        }),
      );
    }
    if (estimate.lookAt) {
      const l = estimate.lookAt;
      this.estimateEntities.push(
        this.v.entities.add({
          position: new ConstantPositionProperty(Cartesian3.fromDegrees(l.lon, l.lat, l.height)),
          point: { pixelSize: 8, color: color, disableDepthTestDistance: Number.POSITIVE_INFINITY },
        }),
      );
    }
    this.render();
  }

  // ------------------------------------------------------------------ flight track
  showTrack(track: FlightTrack | null): void {
    this.clear(this.trackEntities);
    this.dropTrackDrone();
    this.track = track;
    if (!track || track.samples.length === 0) return this.render();
    // Each take separately (an edited video jumps between places at a cut), and within a take
    // one polyline per run of equal confidence, so weak stretches stand out.
    for (const samples of takes(track)) {
      let start = 0;
      for (let i = 1; i <= samples.length; i++) {
        const level = samples[start]!.confidence.level;
        if (i === samples.length || samples[i]!.confidence.level !== level) {
          const positions = samples
            .slice(start, Math.min(i + 1, samples.length))
            .map((s) => toCartesian(s.pose.ecef));
          if (positions.length > 1) {
            this.trackEntities.push(
              this.v.entities.add({
                polyline: {
                  positions,
                  width: 6,
                  material: new PolylineGlowMaterialProperty({
                    color: CONFIDENCE_COLOR[level],
                    glowPower: 0.25,
                  }),
                  arcType: ArcType.NONE,
                },
              }),
            );
          }
          start = i;
        }
      }
      // Where each take begins, so short or one-sample takes are visible too.
      this.trackEntities.push(
        this.v.entities.add({
          position: new ConstantPositionProperty(toCartesian(samples[0]!.pose.ecef)),
          point: {
            pixelSize: 7,
            color: CONFIDENCE_COLOR[samples[0]!.confidence.level],
            outlineColor: Color.BLACK.withAlpha(0.6),
            outlineWidth: 1,
          },
        }),
      );
    }
    this.setTrackTime(track.samples[0]!.t ?? 0);
  }

  setTrackTime(t: number): void {
    if (!this.track || !this.viewer) return;
    const at = poseAt(this.track, t);
    if (!at) return;
    const sample = this.track.samples[at.index]!;
    this.dropTrackDrone();
    // Outside every located take the camera's whereabouts are unknown: show the last known pose, greyed.
    const color = at.gap ? UNKNOWN_COLOR : CONFIDENCE_COLOR[sample.confidence.level];
    this.trackDrone = this.droneEntities(at.pose, null, color);
    if (this.savedFov !== null) this.viewFromPose(at.pose);
    this.render();
  }

  /** Takes the moving drone (its point and frustum) off the map. */
  private dropTrackDrone(): void {
    if (this.trackDrone) this.clear([this.trackDrone.point, ...this.trackDrone.frustum]);
    this.trackDrone = null;
  }

  // ------------------------------------------------------------------ regions & markers
  showRegions(regions: Region[]): void {
    this.clear(this.regionEntities);
    for (const r of regions) {
      this.regionEntities.push(
        this.v.entities.add({
          position: new ConstantPositionProperty(Cartesian3.fromDegrees(r.center.lon, r.center.lat)),
          ellipse: {
            semiMajorAxis: r.radiusM,
            semiMinorAxis: r.radiusM,
            material: new ColorMaterialProperty(ACCENT.withAlpha(0.12)),
            outline: true,
            outlineColor: ACCENT,
            height: 0,
          },
          label: {
            text: r.label,
            font: '600 13px Inter, system-ui, sans-serif',
            fillColor: Color.WHITE,
            style: LabelStyle.FILL_AND_OUTLINE,
            outlineColor: Color.BLACK,
            outlineWidth: 3,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        }),
      );
    }
    this.render();
  }

  setMarkers(markers: MapMarker[]): void {
    this.clear(this.markerEntities);
    for (const m of markers) {
      const color =
        m.tone === 'accent'
          ? ACCENT
          : m.tone === 'suggestion'
            ? Color.fromCssColorString('#a78bfa')
            : Color.WHITE;
      const position = new ConstantPositionProperty(
        Cartesian3.fromDegrees(m.position.lon, m.position.lat, m.position.height),
      );
      if (m.position.height === 0) {
        // A geocoded place: put it on the 3D surface, not inside the ground under it.
        void this.surfaceHeight(m.position).then((h) => {
          if (h !== null) position.setValue(Cartesian3.fromDegrees(m.position.lon, m.position.lat, h));
          this.render();
        });
      }
      this.markerEntities.push(
        this.v.entities.add({
          position,
          point: {
            pixelSize: 14,
            color,
            outlineColor: Color.BLACK,
            outlineWidth: 2,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
          label: {
            text: m.label,
            font: '700 12px Inter, system-ui, sans-serif',
            fillColor: Color.BLACK,
            showBackground: false,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        }),
      );
    }
    this.render();
  }

  // ------------------------------------------------------------------ camera
  flyToEstimate(estimate: Estimate): void {
    const apex = toCartesian(estimate.pose.ecef);
    const target = estimate.lookAt
      ? Cartesian3.fromDegrees(estimate.lookAt.lon, estimate.lookAt.lat, estimate.lookAt.height)
      : apex;
    const centre = Cartesian3.midpoint(apex, target, new Cartesian3());
    const radius = Math.max(120, Cartesian3.distance(apex, target) * 0.8);
    this.v.camera.flyToBoundingSphere(new BoundingSphere(centre, radius), {
      offset: new HeadingPitchRange(
        CMath.toRadians(estimate.pose.heading + 35),
        CMath.toRadians(-32),
        radius * 2.6,
      ),
      duration: 2.2,
    });
  }

  flyToRegion(region: Region): void {
    this.flyToArea(region.center, region.radiusM);
  }

  flyToArea(center: GeoPoint, radiusM: number): void {
    const radius = Math.max(radiusM, 150);
    const flight = ++this.flight;
    if (center.height !== 0) {
      this.frameArea(center, center.height, radius, 1.8);
      return;
    }
    // Height unknown: approach from high above while the 3D surface there loads, then frame it.
    this.frameArea(center, 0, Math.max(radius, SAFE_APPROACH_RADIUS_M), 1.8);
    void this.surfaceHeight(center).then((ground) => {
      if (ground !== null && flight === this.flight && this.viewer)
        this.frameArea(center, ground, radius, 1.4);
    });
  }

  private frameArea(center: GeoPoint, height: number, radius: number, duration: number): void {
    this.v.camera.flyToBoundingSphere(
      new BoundingSphere(Cartesian3.fromDegrees(center.lon, center.lat, height), radius),
      { offset: new HeadingPitchRange(0, CMath.toRadians(-55), radius * 3.2), duration },
    );
  }

  /** Height of the 3D surface at a point (loading its tiles), or null if it cannot be told in time. */
  private async surfaceHeight(p: GeoPoint): Promise<number | null> {
    const scene = this.viewer?.scene;
    if (!scene?.sampleHeightSupported) return null;
    const sample = scene
      .sampleHeightMostDetailed([Cartographic.fromDegrees(p.lon, p.lat)])
      .then(([c]) => (c && Number.isFinite(c.height) ? c.height : null));
    const timeout = sleep(SURFACE_SAMPLE_TIMEOUT_MS).then(() => null);
    try {
      return await Promise.race([sample, timeout]);
    } catch {
      return null;
    }
  }

  flyToTrack(track: FlightTrack): void {
    const sphere = BoundingSphere.fromPoints(track.samples.map((s) => toCartesian(s.pose.ecef)));
    this.v.camera.flyToBoundingSphere(sphere, {
      offset: new HeadingPitchRange(
        CMath.toRadians(20),
        CMath.toRadians(-38),
        Math.max(400, sphere.radius * 3),
      ),
      duration: 2,
    });
  }

  viewFromPose(pose: Pose): void {
    const v = this.v;
    const frustum = v.camera.frustum;
    if (!(frustum instanceof PerspectiveFrustum)) return;
    const canvas = v.scene.canvas;
    const fit = fitDroneView(canvas.clientWidth, canvas.clientHeight, pose);
    this.savedFov ??= frustum.fov ?? null;
    frustum.fov = fit.cesiumFov;
    v.camera.setView({
      destination: toCartesian(pose.ecef),
      orientation: { direction: toCartesian(pose.direction), up: toCartesian(pose.up) },
    });
    v.scene.screenSpaceCameraController.enableInputs = false;
    for (const e of [
      ...this.estimateEntities,
      ...(this.trackDrone ? [this.trackDrone.point, ...this.trackDrone.frustum] : []),
    ])
      e.show = false;
    this.render();
  }

  exitPoseView(): void {
    if (!this.viewer) return;
    const frustum = this.viewer.camera.frustum;
    if (frustum instanceof PerspectiveFrustum && this.savedFov !== null) frustum.fov = this.savedFov;
    this.savedFov = null;
    this.viewer.scene.screenSpaceCameraController.enableInputs = true;
    for (const e of [
      ...this.estimateEntities,
      ...(this.trackDrone ? [this.trackDrone.point, ...this.trackDrone.frustum] : []),
    ])
      e.show = true;
    this.render();
  }

  // ------------------------------------------------------------------ picking
  onSurfaceClick(handler: (point: GeoPoint) => void): () => void {
    const scene = this.v.scene;
    const events = new ScreenSpaceEventHandler(scene.canvas);
    events.setInputAction((click: { position: Cartesian2 }) => {
      let world = scene.pickPositionSupported ? scene.pickPosition(click.position) : undefined;
      world ??= this.v.camera.pickEllipsoid(click.position) ?? undefined;
      if (!world) return;
      const c = Cartographic.fromCartesian(world);
      handler({ lat: CMath.toDegrees(c.latitude), lon: CMath.toDegrees(c.longitude), height: c.height });
    }, ScreenSpaceEventType.LEFT_CLICK);
    return () => events.destroy();
  }
}
