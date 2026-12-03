import { makeEstimate, makeTrack } from './__mock__/fixtures';
import { toCzml, toGeoJson, toKml } from './exports';

describe('exports', () => {
  it('writes a KML camera with tilt measured from nadir', () => {
    const kml = toKml({ photo: makeEstimate(), track: null, warnings: [], attributions: [] }, 'DJI <0001>');
    expect(kml).toContain('<tilt>62</tilt>');
    expect(kml).toContain('<heading>36</heading>');
    expect(kml).toContain('DJI &lt;0001&gt;');
    expect(kml).toContain('<altitudeMode>absolute</altitudeMode>');
  });

  it('writes a GeoJSON point and a flight line', () => {
    const geo = toGeoJson({ photo: makeEstimate(), track: makeTrack(3), warnings: [], attributions: [] }) as {
      features: { geometry: { type: string; coordinates: unknown[] }; properties: Record<string, unknown> }[];
    };
    expect(geo.features.map((f) => f.geometry.type)).toEqual(['Point', 'LineString']);
    expect(geo.features[0]!.properties['heightReference']).toBe('WGS84 ellipsoid');
    expect(geo.features[1]!.geometry.coordinates).toHaveLength(3);
  });

  it('writes a time-dynamic CZML path', () => {
    const czml = toCzml(makeTrack(4, 1)) as [unknown, { position: { cartesian: number[] } }];
    expect(czml[1].position.cartesian).toHaveLength(16);
    expect(czml[1].position.cartesian.slice(0, 4)).toEqual([0, 4089000, 1201000, 4736000]);
  });

  describe('an edited video with two takes', () => {
    const edited = { ...makeTrack(4, 1), breaks: [2] };
    const late = {
      ...edited,
      samples: edited.samples.map((s) => ({ ...s, t: (s.t ?? 0) + 70 })),
    };

    it('writes one line per take', () => {
      const result = { photo: null, track: edited, warnings: [], attributions: [] };
      const geo = toGeoJson(result) as { features: { geometry: { type: string; coordinates: unknown[] } }[] };
      expect(geo.features[0]!.geometry.type).toBe('MultiLineString');
      expect(geo.features[0]!.geometry.coordinates).toHaveLength(2);
      expect(toKml(result, 'clip').match(/<LineString>/g)).toHaveLength(2);
    });

    it('gives each take its own CZML entity and covers the real video times', () => {
      const [doc, ...entities] = toCzml(late) as [
        { clock: { interval: string; currentTime: string } },
        ...{ id: string; availability: string }[],
      ];
      expect(entities.map((e) => e.id)).toEqual(['drone', 'drone-take-2']);
      expect(doc.clock.interval).toBe('2000-01-01T00:00:00.000Z/2000-01-01T00:01:13.000Z');
      expect(doc.clock.currentTime).toBe('2000-01-01T00:01:10.000Z');
      expect(entities[1]!.availability).toBe('2000-01-01T00:01:12.000Z/2000-01-01T00:01:13.000Z');
    });
  });
});
