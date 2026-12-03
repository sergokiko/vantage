import { makeTrack } from './__mock__/fixtures';
import { coveredSpans, directionAgreement, indexAt, poseAt, segments, takeNear, takes } from './track';

describe('flight track playback', () => {
  const track = makeTrack(5, 2);

  it('finds the sample at or before a time', () => {
    expect(indexAt(track, -1)).toBe(0);
    expect(indexAt(track, 0)).toBe(0);
    expect(indexAt(track, 3.9)).toBe(1);
    expect(indexAt(track, 4)).toBe(2);
    expect(indexAt(track, 100)).toBe(4);
    expect(indexAt({ samples: [], breaks: [], durationS: 0, lengthM: 0 }, 1)).toBe(-1);
  });

  it('interpolates position between samples', () => {
    const p = poseAt(track, 3)!;
    expect(p.index).toBe(1);
    expect(p.pose.ecef[0]).toBeCloseTo(4089015);
    expect(p.pose.position.height).toBeCloseTo(351.5);
  });

  it('returns the exact sample at its timestamp and clamps at the ends', () => {
    expect(poseAt(track, 4)!.pose).toBe(track.samples[2]!.pose);
    expect(poseAt(track, 4)!.gap).toBe(false);
    expect(poseAt(track, 99)!.pose).toBe(track.samples[4]!.pose);
    expect(poseAt(track, 99)!.gap).toBe(true); // after the last located moment
    expect(
      poseAt({ ...track, samples: track.samples.map((s) => ({ ...s, t: (s.t ?? 0) + 10 })) }, 3)!.gap,
    ).toBe(true); // before the first
  });

  it('holds the first and last poses a moment past the ends (frames are sampled every 0.5 s)', () => {
    // A chosen part ended at 7.12 s, its last located frame was at 7.0 s: that is still the flight.
    const end = track.samples[4]!.t!;
    expect(poseAt(track, end + 0.5)!.gap).toBe(false);
    expect(poseAt(track, end + 0.5)!.pose).toBe(track.samples[4]!.pose);
    expect(poseAt(track, end + 1)!.gap).toBe(true);
    const later = { ...track, samples: track.samples.map((s) => ({ ...s, t: (s.t ?? 0) + 10 })) };
    expect(poseAt(later, 9.5)!.gap).toBe(false);
    expect(poseAt(later, 9)!.gap).toBe(true);
  });

  describe('an edited video (several takes)', () => {
    const edited = { ...makeTrack(6, 1), breaks: [2, 4] }; // takes at 0-1 s, 2-3 s, 4-5 s

    it('splits samples into takes and their time spans', () => {
      expect(segments(edited)).toEqual([
        [0, 2],
        [2, 4],
        [4, 6],
      ]);
      expect(takes(edited).map((t) => t.length)).toEqual([2, 2, 2]);
      expect(coveredSpans(edited)).toEqual([
        [0, 1],
        [2, 3],
        [4, 5],
      ]);
      expect(segments(track)).toEqual([[0, 5]]);
    });

    it('frames the take playing at a time, or the nearest one', () => {
      expect(takeNear(edited, 2.5).samples).toEqual(edited.samples.slice(2, 4));
      expect(takeNear(edited, 3.8).samples).toEqual(edited.samples.slice(4, 6)); // closer to the third take
      expect(takeNear(edited, -10).breaks).toEqual([]);
      expect(takeNear(edited, -10).durationS).toBe(1);
      expect(takeNear(track, 50)).toBe(track); // a single take is the whole track
    });

    it('never interpolates across a cut', () => {
      const between = poseAt(edited, 1.5)!;
      expect(between.gap).toBe(true);
      expect(between.pose).toBe(edited.samples[1]!.pose);
      const inside = poseAt(edited, 2.5)!;
      expect(inside.gap).toBe(false);
      expect(inside.pose.position.height).toBeCloseTo(352.5);
    });
  });

  it('keeps interpolated orientation orthonormal', () => {
    const t = makeTrack(2, 1);
    t.samples[1]!.pose.direction = [0, 1, 0];
    const p = poseAt(t, 0.5)!.pose;
    expect(Math.hypot(...p.direction)).toBeCloseTo(1);
    expect(p.direction[0]).toBeCloseTo(Math.SQRT1_2);
    expect(directionAgreement(t.samples[0]!.pose, t.samples[1]!.pose)).toBeCloseTo(0);
  });
});
