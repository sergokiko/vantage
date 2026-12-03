import {
  MIN_CLIP_S,
  playbackWindow,
  within,
  filmstripTimes,
  formatClock,
  fractionOf,
  fromClip,
  isTake,
  isWholeVideo,
  moveHandle,
  spanSummary,
  takeAt,
  timeAt,
  toClip,
  wholeVideo,
} from './clip';

describe('choosing a part of a video', () => {
  const span = { start: 10, end: 40 };

  it('moves a handle but keeps it inside the video and clear of the other one', () => {
    expect(moveHandle(span, 'start', 20, 60)).toEqual({ start: 20, end: 40 });
    expect(moveHandle(span, 'start', -5, 60)).toEqual({ start: 0, end: 40 });
    expect(moveHandle(span, 'start', 39.5, 60)).toEqual({ start: 40 - MIN_CLIP_S, end: 40 });
    expect(moveHandle(span, 'end', 99, 60)).toEqual({ start: 10, end: 60 });
    expect(moveHandle(span, 'end', 10.5, 60)).toEqual({ start: 10, end: 10 + MIN_CLIP_S });
  });

  it('copes with a video shorter than the shortest part', () => {
    expect(moveHandle({ start: 0, end: 1.5 }, 'end', 0.2, 1.5)).toEqual({ start: 0, end: 1.5 });
  });

  it('turns pointer positions into times and back', () => {
    expect(timeAt(150, 600, 120)).toBe(30);
    expect(timeAt(-20, 600, 120)).toBe(0);
    expect(timeAt(900, 600, 120)).toBe(120);
    expect(timeAt(10, 0, 120)).toBe(0);
    expect(fractionOf(30, 120)).toBe(0.25);
    expect(fractionOf(30, 0)).toBe(0);
  });

  it('takes filmstrip frames from the middle of equal slots', () => {
    expect(filmstripTimes(10, 5)).toEqual([1, 3, 5, 7, 9]);
    expect(filmstripTimes(0, 5)).toEqual([]);
  });

  it('formats times like a video player', () => {
    expect(formatClock(0)).toBe('0:00');
    expect(formatClock(65.34)).toBe('1:05');
    expect(formatClock(65.34, true)).toBe('1:05.3');
    expect(formatClock(5.04, true)).toBe('0:05.0');
    expect(formatClock(59.97, true)).toBe('1:00.0'); // not 0:60.0
    expect(formatClock(525.99)).toBe('8:46'); // the same as the end handle's 8:46.0
  });

  it('sends a part that reaches the end as "to the end"', () => {
    expect(toClip({ start: 12.3456, end: 59.98 }, 60)).toEqual({ startS: 12.35, endS: null });
    expect(toClip({ start: 0, end: 31.2 }, 60)).toEqual({ startS: 0, endS: 31.2 });
    expect(toClip(wholeVideo(60), 60)).toEqual({ startS: 0, endS: null });
  });

  it('starts from the part the server suggests, or the whole video', () => {
    expect(fromClip({ startS: 6, endS: 20 }, 30)).toEqual({ start: 6, end: 20 });
    expect(fromClip({ startS: 6, endS: null }, 30)).toEqual({ start: 6, end: 30 });
    expect(fromClip(null, 30)).toEqual({ start: 0, end: 30 });
  });

  it('knows which take a moment belongs to', () => {
    const takes: [number, number][] = [
      [0, 6],
      [6, 20],
    ];
    expect(takeAt(takes, 3)).toBe(0);
    expect(takeAt(takes, 6)).toBe(1);
    expect(takeAt(takes, 25)).toBe(-1);
    expect(isTake({ start: 6, end: 20 }, takes[1]!)).toBe(true);
    expect(isTake({ start: 6, end: 18 }, takes[1]!)).toBe(false);
  });
});

describe("the flight player's window", () => {
  it('is the chosen part of the video, not all of it', () => {
    expect(playbackWindow({ startS: 85.7, endS: 121.7 }, 520, 121.5)).toEqual({ start: 85.7, end: 121.7 });
    expect(playbackWindow({ startS: 85.7, endS: null }, 520, 121.5)).toEqual({ start: 85.7, end: 520 });
  });

  it('is the whole video when no part was chosen (a flight log, an older job)', () => {
    expect(playbackWindow(null, 520, 300)).toEqual({ start: 0, end: 520 });
    expect(playbackWindow(undefined, 0, 12)).toEqual({ start: 0, end: 12 }); // length not known yet
  });

  it("trusts the chosen end before the video's length is known", () => {
    expect(playbackWindow({ startS: 85.7, endS: 121.7 }, 0, 100)).toEqual({ start: 85.7, end: 121.7 });
    expect(playbackWindow({ startS: 85.7, endS: null }, 0, 100)).toEqual({ start: 85.7, end: 100 });
  });

  it('cuts the located stretches to the window', () => {
    const spans: [number, number][] = [
      [10, 20],
      [80, 100],
      [120, 130],
    ];
    expect(within(spans, { start: 85, end: 125 })).toEqual([
      [85, 100],
      [120, 125],
    ]);
  });
});

describe("the trimmer's summary", () => {
  it('counts handles within 0.05 s of both ends as the whole video', () => {
    expect(isWholeVideo({ start: 0.04, end: 29.96 }, 30)).toBe(true);
    expect(isWholeVideo({ start: 1, end: 30 }, 30)).toBe(false);
    expect(isWholeVideo({ start: 0, end: 29 }, 30)).toBe(false);
  });

  it('says whether the whole video or one part will be located', () => {
    expect(spanSummary(null, null)).toBe('Loading the video…');
    expect(spanSummary({ start: 0, end: 30 }, 30)).toBe('The whole video (0:30) will be located.');
    expect(spanSummary({ start: 6, end: 20 }, 30)).toBe('Locating 0:06–0:20, 14 s of 0:30.');
  });
});
