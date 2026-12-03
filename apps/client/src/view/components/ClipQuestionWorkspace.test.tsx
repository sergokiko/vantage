import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeJobsApi } from '@/app/__mock__/fakes';
import { makeJob } from '@/domain/__mock__/fixtures';
import type { ChooseClipRequest } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { ClipQuestionWorkspace } from './ClipQuestionWorkspace';

const QUESTION: ChooseClipRequest = {
  kind: 'choose_clip',
  question: 'This video has 3 takes. Choose one flight to locate.',
  videoUrl: '/api/media/med_0123456789abcdef',
  durationS: 30,
  takes: [
    [0, 6],
    [6, 20],
    [20, 30],
  ],
  suggested: { startS: 6, endS: 20 },
};

describe('choosing the flight a link downloaded to', () => {
  it('opens with the whole video selected, the takes one click away', () => {
    const job = makeJob({ status: 'awaiting_input', pendingInput: { ...QUESTION, suggested: null } });
    renderWithFakes(<ClipQuestionWorkspace job={job} request={{ ...QUESTION, suggested: null }} />);
    expect(screen.getByTestId('trim-summary')).toHaveTextContent('The whole video (0:30) will be located.');
    expect(screen.getByRole('button', { name: 'Take 2 · 0:06–0:20' })).toHaveAttribute(
      'aria-pressed',
      'false',
    );
  });

  it('starts from a part the server suggests and sends the part chosen', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob({ status: 'queued' });
    const job = makeJob({ status: 'awaiting_input', pendingInput: QUESTION });
    renderWithFakes(<ClipQuestionWorkspace job={job} request={QUESTION} />, { api });
    const user = userEvent.setup();

    expect(screen.getByText(QUESTION.question)).toBeInTheDocument();
    expect(screen.getByTestId('trim-summary')).toHaveTextContent('Locating 0:06–0:20, 14 s of 0:30.');
    await user.click(screen.getByRole('button', { name: 'Take 3 · 0:20–0:30' }));
    expect(screen.getByTestId('trim-summary')).toHaveTextContent('Locating 0:20–0:30');
    await user.click(screen.getByRole('button', { name: /Locate this flight/ }));

    await waitFor(() => expect(api.answers).toHaveLength(1));
    expect(api.answers[0]).toEqual({ id: job.id, answer: { kind: 'clip', startS: 20, endS: null } });
  });
});
