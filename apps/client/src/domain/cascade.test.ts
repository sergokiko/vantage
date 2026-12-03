import { makeEvent, makeJob } from './__mock__/fixtures';
import { progressOf, shownEvents, shownLines, stagePlan, stageViews } from './cascade';

describe('cascade presentation', () => {
  it('shows the full search path for a photo that has no metadata yet', () => {
    const job = makeJob({
      stage: 'coarse',
      events: [makeEvent({ stage: 'metadata' }), makeEvent({ stage: 'coarse' })],
    });
    expect(stagePlan(job)).toEqual(['metadata', 'coarse', 'fine', 'verify']);
    expect(stageViews(job).map((v) => v.state)).toEqual(['done', 'active', 'pending', 'pending']);
  });

  it('drops the visual search when metadata located the photo', () => {
    const job = makeJob({
      status: 'done',
      stage: 'verify',
      events: [makeEvent({ stage: 'metadata' }), makeEvent({ stage: 'verify' })],
    });
    expect(stagePlan(job)).toEqual(['metadata', 'verify']);
    expect(progressOf(job)).toBe(1);
  });

  it('uses the track stage for videos and an ingest stage for links', () => {
    const job = makeJob({ sourceUrl: 'https://youtu.be/x', media: null, stage: 'ingest' });
    expect(stagePlan(job)).toEqual(['ingest', 'metadata', 'coarse', 'track', 'verify']);
  });

  it('marks the asking stage as waiting', () => {
    const job = makeJob({
      status: 'awaiting_input',
      stage: 'coarse',
      events: [makeEvent({ stage: 'coarse', kind: 'asked' })],
    });
    expect(stageViews(job).find((v) => v.id === 'coarse')?.state).toBe('waiting');
  });

  it('reports partial progress from the active stage', () => {
    const job = makeJob({
      stage: 'fine',
      events: [
        makeEvent({ stage: 'metadata' }),
        makeEvent({ stage: 'coarse' }),
        makeEvent({ stage: 'fine', data: { fraction: 0.5 } }),
      ],
    });
    expect(progressOf(job)).toBeCloseTo((2 + 0.5) / 4);
  });

  it('shows only the latest of a run of progress updates', () => {
    const job = makeJob({
      sourceUrl: 'https://youtu.be/x',
      media: null,
      stage: 'ingest',
      events: [
        makeEvent({ stage: 'ingest', message: 'downloading the video' }),
        makeEvent({ stage: 'ingest', message: 'downloading the video: 45%', data: { fraction: 0.45 } }),
        makeEvent({ stage: 'ingest', message: 'downloading the video: 47%', data: { fraction: 0.47 } }),
      ],
    });
    const ingest = stageViews(job).find((v) => v.id === 'ingest')!;
    expect(shownEvents(ingest).map((e) => e.message)).toEqual(['downloading the video: 47%']);
  });

  it('keeps evidence lines between progress runs, and hides progress once a stage is done', () => {
    const events = [
      makeEvent({ stage: 'fine', message: 'tried 12/205 viewpoints' }),
      makeEvent({ stage: 'fine', message: 'tried 24/205 viewpoints' }),
      makeEvent({ stage: 'fine', kind: 'evidence', message: 'searching wider' }),
      makeEvent({ stage: 'fine', message: 'tried 12/240 viewpoints' }),
    ];
    const running = { id: 'fine' as const, title: '', description: '', state: 'active' as const, events };
    expect(shownEvents(running).map((e) => e.message)).toEqual([
      'tried 24/205 viewpoints',
      'searching wider',
      'tried 12/240 viewpoints',
    ]);
    expect(shownEvents({ ...running, state: 'done' }).map((e) => e.message)).toEqual(['searching wider']);
  });

  it('keeps one line for a run of progress updates, so it updates in place instead of blinking', () => {
    const first = makeEvent({
      stage: 'ingest',
      message: 'downloading the video: 2%',
      data: { fraction: 0.02 },
    });
    const view = {
      id: 'ingest' as const,
      title: '',
      description: '',
      state: 'active' as const,
      events: [first],
    };
    const before = shownLines(view);
    const next = makeEvent({
      stage: 'ingest',
      message: 'downloading the video: 4%',
      data: { fraction: 0.04 },
    });
    const after = shownLines({ ...view, events: [first, next] });
    expect(after).toHaveLength(1);
    expect(after[0]!.key).toBe(before[0]!.key);
    expect(after[0]!.event.message).toBe('downloading the video: 4%');
  });
});
