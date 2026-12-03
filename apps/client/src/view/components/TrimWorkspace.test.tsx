import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeJobsApi } from '@/app/__mock__/fakes';
import { makeJob } from '@/domain/__mock__/fixtures';
import type { ChooseClipRequest } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { StartPanel } from './StartPanel';
import { ClipQuestionWorkspace, DraftTrimWorkspace } from './TrimWorkspace';

beforeAll(() => {
  URL.createObjectURL = vi.fn(() => 'blob:video');
  URL.revokeObjectURL = vi.fn();
});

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

function layOut() {
  vi.spyOn(screen.getByTestId('trim-track'), 'getBoundingClientRect').mockReturnValue({
    left: 0,
    top: 0,
    width: 600,
    height: 56,
    right: 600,
    bottom: 56,
    x: 0,
    y: 0,
    toJSON: () => ({}),
  });
}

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

describe('trimming a video before it is uploaded', () => {
  it('opens the trimmer for a picked video and uploads only the chosen part', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(
      <>
        <StartPanel />
        <DraftTrimWorkspace />
      </>,
      { api },
    );
    const user = userEvent.setup();
    expect(screen.queryByTestId('trim-workspace')).not.toBeInTheDocument();

    await user.upload(
      screen.getByTestId('file-input'),
      new File(['mp4'], 'montage.mp4', { type: 'video/mp4' }),
    );
    expect(screen.getByTestId('trim-workspace')).toBeInTheDocument();
    expect(screen.getByTestId('chosen-part')).toHaveTextContent('Choose the flight on the right');

    const video = screen.getByTestId('trim-preview');
    expect(video).toHaveAttribute('src', 'blob:video');
    Object.defineProperty(video, 'duration', { configurable: true, value: 60 });
    fireEvent.loadedMetadata(video);
    expect(screen.getByTestId('chosen-part')).toHaveTextContent('Whole video, 1:00');
    expect(screen.getByTestId('trim-summary')).toHaveTextContent('The whole video (1:00) will be located.');

    layOut();
    const end = screen.getByRole('slider', { name: 'End of the flight' });
    fireEvent.pointerDown(end, { clientX: 608, pointerId: 1 }); // the grip, just right of the end
    fireEvent.pointerMove(end, { clientX: 458, pointerId: 1 }); // the grip keeps its 8 px offset: 45 s
    fireEvent.pointerUp(end, { pointerId: 1 });
    expect(screen.getByTestId('chosen-part')).toHaveTextContent('Flight 0:00–0:45 of 1:00');

    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads).toHaveLength(1));
    expect(api.uploads[0]?.clip).toEqual({ startS: 0, endS: 45 });
  });

  it('closes the trimmer when a photo is picked instead', async () => {
    renderWithFakes(
      <>
        <StartPanel />
        <DraftTrimWorkspace />
      </>,
    );
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('file-input'), new File(['mp4'], 'a.mp4', { type: 'video/mp4' }));
    expect(screen.getByTestId('trim-workspace')).toBeInTheDocument();
    await user.upload(screen.getByTestId('file-input'), new File(['jpg'], 'a.jpg', { type: 'image/jpeg' }));
    expect(screen.queryByTestId('trim-workspace')).not.toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:video');
  });

  it('leaves the choice to the server when the browser cannot read the video', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    await user.upload(
      screen.getByTestId('file-input'),
      new File(['mp4'], 'hevc.mov', { type: 'video/quicktime' }),
    );
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads).toHaveLength(1));
    expect(api.uploads[0]?.clip).toBeUndefined(); // the server will ask which flight
  });
});
