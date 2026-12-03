import { act, screen, waitFor } from '@testing-library/react';

import { FakeJobEvents, FakeJobsApi, FakeMapView } from '@/app/__mock__/fakes';
import { makeEstimate, makeEvent, makeJob } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from './__mock__/render';
import { App } from './App';

describe('App', () => {
  afterEach(() => window.history.replaceState(null, '', '/'));

  it('restores a job from the address bar and follows its live updates to the result', async () => {
    const running = makeJob({
      status: 'running',
      stage: 'metadata',
      events: [makeEvent({ stage: 'metadata', message: 'reading tags' })],
    });
    const api = new FakeJobsApi();
    api.put(running);
    const events = new FakeJobEvents();
    const map = new FakeMapView();
    window.history.replaceState(null, '', `/?job=${running.id}`);

    renderWithFakes(<App />, { api, events, map });
    expect(await screen.findByText('reading tags')).toBeInTheDocument();
    expect(screen.getByTestId('job-status')).toHaveTextContent('Working');

    const done = makeJob({
      status: 'done',
      stage: 'verify',
      result: { photo: makeEstimate(), track: null, warnings: [], attributions: [] },
      events: [makeEvent({ stage: 'metadata' }), makeEvent({ stage: 'verify' })],
    });
    act(() => events.emit(done));

    expect(await screen.findByTestId('result')).toBeInTheDocument();
    await waitFor(() => expect(map.estimate).not.toBeNull());
    expect(map.flights).toContain('estimate');
    expect(window.location.search).toBe(`?job=${running.id}`);
  });

  it('starts on the upload panel', async () => {
    renderWithFakes(<App />);
    expect(await screen.findByRole('heading', { name: 'Find where it was shot' })).toBeInTheDocument();
  });
});
