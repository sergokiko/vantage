import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeJobsApi } from '@/app/__mock__/fakes';
import { makeEvent, makeJob } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { JobPanel } from './JobPanel';

describe('JobPanel', () => {
  it('lets a running job be cancelled', async () => {
    const job = makeJob({ status: 'running', events: [makeEvent()] });
    const api = new FakeJobsApi();
    api.put(job);
    renderWithFakes(<JobPanel job={job} />, { api });
    await userEvent.click(screen.getByRole('button', { name: /Cancel/ }));
    await waitFor(() => expect(api.cancels).toEqual([job.id]));
  });

  it('explains a failure and offers a fresh start', () => {
    const job = makeJob({
      status: 'failed',
      error: { code: 'video_download_failed', message: 'upload the file instead' },
    });
    renderWithFakes(<JobPanel job={job} />);
    expect(screen.getByRole('alert')).toHaveTextContent('upload the file instead');
    expect(screen.getByRole('button', { name: /Try another file/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cancel/ })).not.toBeInTheDocument();
  });

  it('points to the pairing workspace when it needs point pairs', () => {
    const job = makeJob({
      status: 'awaiting_input',
      stage: 'fine',
      pendingInput: {
        kind: 'pair_points',
        question: 'pair',
        imageUrl: '/i.jpg',
        imageWidth: 10,
        imageHeight: 10,
        region: {
          center: { lat: 0, lon: 0, height: 0 },
          radiusM: 100,
          label: 'x',
          source: 'user_pin',
          confidence: 1,
        },
        suggestions: [],
        minPairs: 4,
      },
    });
    renderWithFakes(<JobPanel job={job} />);
    expect(screen.getByText(/Pair a few points/)).toBeInTheDocument();
    expect(screen.getByTestId('job-status')).toHaveTextContent('Needs your help');
  });
});
