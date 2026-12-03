import { makeJob } from './__mock__/fixtures';
import type { PairPointsRequest } from './model';
import { pendingQuestion } from './questions';

const pairs: PairPointsRequest = {
  kind: 'pair_points',
  question: 'Mark 4-6 spots',
  imageUrl: '/api/media/med_1',
  imageWidth: 4000,
  imageHeight: 3000,
  region: {
    center: { lat: 50.09, lon: 14.4, height: 0 },
    radiusM: 300,
    label: 'pin',
    source: 'user_pin',
    confidence: 1,
  },
  suggestions: [],
  minPairs: 4,
};

describe('pendingQuestion', () => {
  it('hands each panel the question of its kind', () => {
    const job = makeJob({ status: 'awaiting_input', pendingInput: pairs });
    expect(pendingQuestion(job, 'pair_points')).toBe(pairs);
    expect(pendingQuestion(job, 'choose_clip')).toBeNull();
    expect(pendingQuestion(job, 'choose_region')).toBeNull();
  });

  it('ignores a question left on a job that is no longer waiting', () => {
    expect(pendingQuestion(makeJob({ status: 'running', pendingInput: pairs }), 'pair_points')).toBeNull();
  });

  it('has no question without a job', () => {
    expect(pendingQuestion(null, 'pair_points')).toBeNull();
    expect(pendingQuestion(undefined, 'choose_region')).toBeNull();
  });
});
