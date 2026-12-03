/**
 * Results as standard geodata files: KML (opens in Google Earth with the camera set
 * up), GeoJSON (GIS tools) and CZML (Cesium, with time-dynamic flight paths).
 * Heights are ellipsoidal, as everywhere in the app.
 */
import type { Estimate, FlightTrack, LocalizationResult } from './model';
import { takes } from './track';

const esc = (s: string): string =>
  s.replace(
    /[<>&'"]/g,
    (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' })[c]!,
  );

function kmlCamera(e: Estimate): string {
  const p = e.pose;
  // KML tilt: 0 = looking straight down, 90 = horizon.
  return `<Camera><longitude>${p.position.lon}</longitude><latitude>${p.position.lat}</latitude><altitude>${p.position.height}</altitude><heading>${p.heading}</heading><tilt>${90 + p.pitch}</tilt><roll>${p.roll}</roll><altitudeMode>absolute</altitudeMode></Camera>`;
}

export function toKml(result: LocalizationResult, name: string): string {
  const parts: string[] = [];
  if (result.photo) {
    const e = result.photo;
    parts.push(
      `<Placemark><name>${esc(name)}</name><description>${esc(e.confidence.label)}</description>${kmlCamera(e)}` +
        `<Point><altitudeMode>absolute</altitudeMode><coordinates>${e.pose.position.lon},${e.pose.position.lat},${e.pose.position.height}</coordinates></Point></Placemark>`,
    );
  }
  if (result.track) {
    // One line per take: an edited video's takes were filmed in different places.
    const lines = takes(result.track).map((samples) => {
      const coords = samples
        .map((s) => `${s.pose.position.lon},${s.pose.position.lat},${s.pose.position.height}`)
        .join(' ');
      return `<LineString><altitudeMode>absolute</altitudeMode><coordinates>${coords}</coordinates></LineString>`;
    });
    const geometry = lines.length === 1 ? lines[0]! : `<MultiGeometry>${lines.join('')}</MultiGeometry>`;
    parts.push(`<Placemark><name>${esc(name)} flight path</name>${geometry}</Placemark>`);
  }
  return `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>${esc(name)}</name>${parts.join('')}</Document></kml>\n`;
}

function featureProps(e: Estimate): Record<string, unknown> {
  return {
    heading: e.pose.heading,
    pitch: e.pose.pitch,
    roll: e.pose.roll,
    hfov: e.pose.hfov,
    provenance: e.provenance,
    confidence: e.confidence.level,
    label: e.confidence.label,
    heightReference: 'WGS84 ellipsoid',
    ...(e.t != null ? { t: e.t } : {}),
  };
}

export function toGeoJson(result: LocalizationResult): object {
  const features: object[] = [];
  if (result.photo) {
    const p = result.photo.pose.position;
    features.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [p.lon, p.lat, p.height] },
      properties: featureProps(result.photo),
    });
  }
  if (result.track) {
    const lines = takes(result.track).map((samples) =>
      samples.map((s) => [s.pose.position.lon, s.pose.position.lat, s.pose.position.height]),
    );
    features.push({
      type: 'Feature',
      geometry:
        lines.length === 1
          ? { type: 'LineString', coordinates: lines[0] }
          : { type: 'MultiLineString', coordinates: lines },
      properties: {
        samples: result.track.samples.length,
        takes: lines.length,
        durationS: result.track.durationS,
      },
    });
  }
  return { type: 'FeatureCollection', features };
}

export function toCzml(track: FlightTrack, start: Date = new Date('2000-01-01T00:00:00Z')): object[] {
  // Times are video seconds from `start`; each take is its own entity so no path joins two takes.
  const epoch = start.toISOString();
  const at = (seconds: number) => new Date(start.getTime() + seconds * 1000).toISOString();
  const last = track.samples[track.samples.length - 1]?.t ?? 0;
  return [
    {
      id: 'document',
      name: 'flight',
      version: '1.0',
      clock: { interval: `${epoch}/${at(last)}`, currentTime: at(track.samples[0]?.t ?? 0) },
    },
    ...takes(track).map((samples, k) => ({
      id: k === 0 ? 'drone' : `drone-take-${k + 1}`,
      availability: `${at(samples[0]?.t ?? 0)}/${at(samples[samples.length - 1]?.t ?? 0)}`,
      position: { epoch, cartesian: samples.flatMap((s) => [s.t ?? 0, ...s.pose.ecef]) },
      path: { material: { solidColor: { color: { rgba: [94, 234, 212, 255] } } }, width: 3, leadTime: 0 },
      point: { pixelSize: 10, color: { rgba: [255, 255, 255, 255] } },
    })),
  ];
}
