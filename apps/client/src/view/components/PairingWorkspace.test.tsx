import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeJobsApi, FakeMapView } from '@/app/__mock__/fakes';
import { makeJob } from '@/domain/__mock__/fixtures';
import type { PairPointsRequest } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { PairingWorkspace } from './PairingWorkspace';

const request: PairPointsRequest = {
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
  suggestions: Array.from({ length: 4 }, (_, i) => ({
    pixel: [500 * (i + 1), 400 * (i + 1)] as [number, number],
    world: { lat: 50.09 + i * 1e-4, lon: 14.4, height: 220 },
    score: 0.9,
  })),
  minPairs: 4,
};

function setup() {
  const job = makeJob({ status: 'awaiting_input', stage: 'fine', pendingInput: request });
  const api = new FakeJobsApi();
  api.put(job);
  const map = new FakeMapView();
  const utils = renderWithFakes(<PairingWorkspace job={job} request={request} />, { api, map });
  const img = screen.getByAltText('Photo to pair');
  img.getBoundingClientRect = () => ({
    left: 0,
    top: 0,
    width: 400,
    height: 300,
    right: 400,
    bottom: 300,
    x: 0,
    y: 0,
    toJSON: () => ({}),
  });
  return { ...utils, job, img };
}

describe('PairingWorkspace', () => {
  it('pairs a photo click with a map click, in image pixels', async () => {
    const { img, map } = setup();
    expect(screen.getByRole('button', { name: /Pair 4 more points/ })).toBeDisabled();
    fireEvent.click(img, { clientX: 100, clientY: 75 }); // a quarter of the way in
    map.clickSurface({ lat: 50.0901, lon: 14.4002, height: 231 });
    await waitFor(() => expect(map.markers.filter((m) => m.tone === 'accent')).toHaveLength(1));
    expect(screen.getByRole('button', { name: /Pair 3 more points/ })).toBeDisabled();
  });

  it('accepts suggested pairs and submits them', async () => {
    const { api, job } = setup();
    await userEvent.click(screen.getByRole('button', { name: /Use 4 suggested pairs/ }));
    const submit = screen.getByRole('button', { name: /Solve with 4 pairs/ });
    await userEvent.click(submit);
    await waitFor(() => expect(api.answers).toHaveLength(1));
    const answer = api.answers[0]!;
    expect(answer.id).toBe(job.id);
    expect(answer.answer).toMatchObject({ kind: 'point_pairs' });
    expect(answer.answer.kind === 'point_pairs' && answer.answer.pairs[1]).toEqual({
      pixel: [1000, 800],
      world: { lat: expect.closeTo(50.0901, 9) as number, lon: 14.4, height: 220 },
    });
  });

  it('shows the suggestions on the map and flies to the search area', () => {
    const { map } = setup();
    expect(map.markers.filter((m) => m.tone === 'suggestion')).toHaveLength(4);
    expect(map.flights).toContain('region');
  });
});
