import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { DEMO_CONFIG, FakeJobsApi, FakeMapView } from '@/app/__mock__/fakes';
import { makeJob } from '@/domain/__mock__/fixtures';
import type { ChooseRegionRequest, Place } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { RegionPrompt } from './RegionPrompt';

const request: ChooseRegionRequest = {
  kind: 'choose_region',
  question: 'Where was this taken?',
  candidates: [
    {
      center: { lat: 50.09, lon: 14.4, height: 0 },
      radiusM: 350,
      label: 'Prague Castle',
      source: 'landmark',
      confidence: 0.6,
    },
    {
      center: { lat: 47.5, lon: 19.04, height: 0 },
      radiusM: 9000,
      label: 'Budapest',
      source: 'model_guess',
      confidence: 0.3,
    },
  ],
};

function setup() {
  const job = makeJob({ status: 'awaiting_input', stage: 'coarse', pendingInput: request });
  const api = new FakeJobsApi();
  api.put(job);
  return { job, ...renderWithFakes(<RegionPrompt job={job} request={request} />, { api }) };
}

describe('RegionPrompt', () => {
  it('answers with a suggested place in one click', async () => {
    const { api, job } = setup();
    await userEvent.click(screen.getByRole('button', { name: /Prague Castle/ }));
    await waitFor(() => expect(api.answers).toHaveLength(1));
    expect(api.answers[0]).toEqual({
      id: job.id,
      answer: { kind: 'region', center: request.candidates[0]!.center, radiusM: 350, label: 'Prague Castle' },
    });
  });

  it('caps very large regions so the 3D search stays tractable', async () => {
    const { api } = setup();
    await userEvent.click(screen.getByRole('button', { name: /Budapest/ }));
    await waitFor(() => expect(api.answers[0]?.answer).toMatchObject({ radiusM: 1500 }));
  });

  it('lets the user drop a pin on the 3D map', async () => {
    const map = new FakeMapView();
    const job = makeJob({ status: 'awaiting_input', pendingInput: request });
    const api = new FakeJobsApi();
    api.put(job);
    renderWithFakes(<RegionPrompt job={job} request={request} />, { api, map });
    await userEvent.click(screen.getByRole('button', { name: /Drop a pin/ }));
    map.clickSurface({ lat: 50.1, lon: 14.41, height: 230 });
    expect(map.markers).toHaveLength(1);
    await userEvent.click(await screen.findByRole('button', { name: /Search here/ }));
    await waitFor(() =>
      expect(api.answers[0]?.answer).toEqual({
        kind: 'region',
        center: { lat: 50.1, lon: 14.41, height: 0 },
        radiusM: 400,
        label: 'your pin',
      }),
    );
  });

  it('shows place names on the 3D map while a place is being chosen', () => {
    const map = new FakeMapView();
    const job = makeJob({ status: 'awaiting_input', pendingInput: request });
    const { unmount } = renderWithFakes(<RegionPrompt job={job} request={request} />, { map });
    expect(map.placeLabels).toBe(true);
    unmount();
    expect(map.placeLabels).toBe(false);
  });

  describe('place search', () => {
    const bridge: Place = {
      label: 'Karlův most',
      detail: 'Praha, Česko',
      center: { lat: 50.0865, lon: 14.4114, height: 0 },
      radiusM: 300,
      isLandmark: true,
    };
    const city: Place = {
      label: 'Prague',
      detail: 'Czechia',
      center: { lat: 50.0755, lon: 14.4378, height: 0 },
      radiusM: 9000,
      isLandmark: false,
    };

    function searchSetup() {
      const map = new FakeMapView();
      const job = makeJob({ status: 'awaiting_input', pendingInput: { ...request, candidates: [] } });
      const api = new FakeJobsApi();
      api.config = { ...DEMO_CONFIG, placeSearch: true };
      api.places = [bridge, city];
      api.put(job);
      renderWithFakes(<RegionPrompt job={job} request={{ ...request, candidates: [] }} />, { api, map });
      return { api, map };
    }

    it('flies to a landmark it finds and pins it, ready to search from', async () => {
      const { api, map } = searchSetup();
      await userEvent.type(await screen.findByLabelText('Search for a place'), 'Charles Bridge');
      await userEvent.click(await screen.findByRole('button', { name: /Karlův most/ }));
      expect(api.searches).toEqual(['Charles Bridge']); // one request after the pause in typing
      expect(map.flights).toEqual(['area 50.0865,14.4114 300']);
      expect(map.markers).toMatchObject([{ position: bridge.center }]);
      await userEvent.click(screen.getByRole('button', { name: /Search here/ }));
      await waitFor(() =>
        expect(api.answers[0]?.answer).toEqual({
          kind: 'region',
          center: bridge.center,
          radiusM: 400,
          label: 'Karlův most',
        }),
      );
    });

    it('flies to a whole city without pinning it: the user still clicks the spot', async () => {
      const { map } = searchSetup();
      await userEvent.type(await screen.findByLabelText('Search for a place'), 'Prague{Enter}');
      await userEvent.click(await screen.findByRole('button', { name: /^Prague/ }));
      expect(map.flights).toEqual(['area 50.0755,14.4378 4000']); // its centre, not all 9 km
      expect(map.markers).toEqual([]);
      expect(screen.queryByRole('button', { name: /Search here/ })).not.toBeInTheDocument();
      map.clickSurface({ lat: 50.09, lon: 14.42, height: 200 });
      expect(await screen.findByRole('button', { name: /Search here/ })).toBeInTheDocument();
    });

    it('is not offered when the server cannot search', async () => {
      setup();
      await screen.findByRole('button', { name: /Prague Castle/ });
      expect(screen.queryByLabelText('Search for a place')).not.toBeInTheDocument();
    });
  });
});
