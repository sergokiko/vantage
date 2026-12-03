import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeJobsApi } from '@/app/__mock__/fakes';
import { makeJob } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { DraftTrimWorkspace } from './DraftTrimWorkspace';
import { StartPanel } from './StartPanel';

beforeAll(() => {
  URL.createObjectURL = vi.fn(() => 'blob:video');
  URL.revokeObjectURL = vi.fn();
});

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
