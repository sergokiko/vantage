import { completePairs, createSessionStore } from './sessionStore';

const P = { lat: 1, lon: 2, height: 3 };
const W1 = { lat: 50.1, lon: 14.1, height: 200 };
const W2 = { lat: 50.2, lon: 14.2, height: 210 };
const W3 = { lat: 50.3, lon: 14.3, height: 220 };

describe('session store: point pairing', () => {
  it('pairs each photo point with the map point clicked after it', () => {
    const s = createSessionStore();
    s.getState().setPairPixel([10, 20]);
    expect(s.getState().activePair).toBe(0);
    s.getState().setPairWorld(W1);
    expect(s.getState().activePair).toBe(1);
    s.getState().setPairPixel([30, 40]);
    s.getState().setPairWorld(W2);
    expect(s.getState().pairs).toEqual([
      { pixel: [10, 20], world: W1 },
      { pixel: [30, 40], world: W2 },
    ]);
    expect(s.getState().activePair).toBe(2);
  });

  it('pairs each map point with the photo point clicked after it', () => {
    const s = createSessionStore();
    s.getState().setPairWorld(W1);
    expect(s.getState().activePair).toBe(0);
    s.getState().setPairPixel([10, 20]);
    expect(s.getState().activePair).toBe(1);
    s.getState().setPairWorld(W2);
    s.getState().setPairPixel([30, 40]);
    s.getState().setPairWorld(W3);
    s.getState().setPairPixel([50, 60]);
    expect(s.getState().pairs).toEqual([
      { pixel: [10, 20], world: W1 },
      { pixel: [30, 40], world: W2 },
      { pixel: [50, 60], world: W3 },
    ]);
  });

  it('starts a new pair after one clicked map first, whichever side comes next', () => {
    const s = createSessionStore();
    s.getState().setPairPixel([10, 20]); // photo first
    s.getState().setPairWorld(W1);
    s.getState().setPairWorld(W2); // map first
    s.getState().setPairPixel([30, 40]);
    s.getState().setPairPixel([50, 60]); // photo first again: a new pair, not pair 2 overwritten
    s.getState().setPairWorld(W3);
    expect(s.getState().pairs).toEqual([
      { pixel: [10, 20], world: W1 },
      { pixel: [30, 40], world: W2 },
      { pixel: [50, 60], world: W3 },
    ]);
    expect(completePairs(s.getState().pairs)).toHaveLength(3);
  });

  it('removes and re-selects pairs', () => {
    const s = createSessionStore();
    s.getState().addPair({ pixel: [1, 1], world: P });
    s.getState().addPair({ pixel: [2, 2], world: P });
    s.getState().removePair(0);
    expect(s.getState().pairs).toHaveLength(1);
    s.getState().selectPair(0);
    s.getState().setPairPixel([9, 9]);
    expect(s.getState().pairs[0]!.pixel).toEqual([9, 9]);
  });

  it('clamps overlay opacity and resets per job', () => {
    URL.revokeObjectURL = vi.fn();
    const s = createSessionStore();
    s.getState().setOverlayOpacity(3);
    expect(s.getState().overlayOpacity).toBe(1);
    s.getState().startJob('job_1', 'blob:a', P);
    s.getState().setDroneView(true);
    s.getState().startJob('job_2', 'blob:b');
    expect(s.getState()).toMatchObject({ jobId: 'job_2', droneView: false, groundTruth: null });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:a');
  });
});
