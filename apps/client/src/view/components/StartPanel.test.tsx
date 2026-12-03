import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { DEMO_CONFIG, FakeJobsApi } from '@/app/__mock__/fakes';
import { ApiError } from '@/app/port/JobsApi';
import { makeJob } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { StartPanel } from './StartPanel';

beforeAll(() => {
  URL.createObjectURL = vi.fn(() => 'blob:preview');
  URL.revokeObjectURL = vi.fn();
});

const photo = new File(['jpeg'], 'DJI_0001.JPG', { type: 'image/jpeg' });
const srt = new File(['1'], 'DJI_0002.SRT', { type: '' });
const video = new File(['mp4'], 'DJI_0002.MP4', { type: 'video/mp4' });
const LINK = 'https://youtu.be/k7Fd2pQx9Lm';

describe('StartPanel', () => {
  it('says up front where the camera is hard to find', () => {
    renderWithFakes(<StartPanel />, { api: new FakeJobsApi() });
    const note = screen.getByTestId('coverage-note');
    expect(note).toHaveTextContent(/works best where the map shows 3D buildings/i);
    expect(note).toHaveTextContent(/outside towns/);
    expect(note).toHaveTextContent(/unless the file has GPS/);
  });

  it('uploads a photo with the optional hint', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();

    await user.upload(screen.getByTestId('file-input'), photo);
    await user.type(screen.getByPlaceholderText(/Prague/), 'Vienna');
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));

    await waitFor(() => expect(api.uploads).toHaveLength(1));
    expect(api.uploads[0]).toMatchObject({ file: photo, hint: 'Vienna', allowAi: true, refineGps: true });
  });

  it('lets a photo skip the 3D check of its GPS; videos never ask for it', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();

    await user.upload(screen.getByTestId('file-input'), video);
    expect(screen.queryByRole('switch', { name: /Check GPS/ })).not.toBeInTheDocument();
    await user.upload(screen.getByTestId('file-input'), photo);
    await user.click(screen.getByRole('switch', { name: /Check GPS/ }));
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads[0]).toMatchObject({ file: photo, refineGps: false }));
  });

  it('pairs a video with its flight log and ignores other files', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup({ applyAccept: false });

    await user.upload(screen.getByTestId('file-input'), [
      video,
      srt,
      new File(['x'], 'notes.txt', { type: 'text/plain' }),
    ]);
    expect(screen.getByRole('list', { name: 'Selected files' })).toHaveTextContent('DJI_0002.MP4');
    expect(screen.getByText('flight log')).toBeInTheDocument();
    expect(screen.getByText(/Ignored notes.txt/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads[0]).toMatchObject({ file: video, sidecar: srt }));
  });

  it('fetches a link with its own button; "Locate the camera" is for files', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob({ sourceUrl: LINK, media: null });
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    const fetchButton = await screen.findByRole('button', { name: 'Fetch' });
    expect(fetchButton).toBeDisabled();
    await user.type(screen.getByLabelText('Video link'), LINK);
    expect(screen.getByRole('button', { name: /Locate the camera/ })).toBeDisabled();
    await user.click(fetchButton);
    await waitFor(() => expect(api.links).toEqual([{ url: LINK, hint: undefined, allowAi: true }]));
  });

  it('fetches a link on Enter, with the hint', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob({ sourceUrl: LINK, media: null });
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/Prague/), 'Hong Kong');
    await user.type(await screen.findByLabelText('Video link'), `${LINK}{Enter}`);
    await waitFor(() => expect(api.links).toEqual([{ url: LINK, hint: 'Hong Kong', allowAi: true }]));
  });

  it('does not fetch something that is not a link', async () => {
    renderWithFakes(<StartPanel />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Video link'), 'hong kong drone');
    expect(screen.getByRole('button', { name: 'Fetch' })).toBeDisabled();
  });

  it('fetches only YouTube videos, and says so (the server refuses other links)', async () => {
    const api = new FakeJobsApi();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    const field = await screen.findByLabelText('Video link');
    await user.type(field, 'https://vimeo.com/123456789{Enter}');
    expect(screen.getByRole('button', { name: 'Fetch' })).toBeDisabled();
    expect(field).toHaveAccessibleDescription(/Only YouTube video links can be fetched/);
    expect(api.links).toEqual([]);

    await user.clear(field);
    await user.type(field, LINK);
    expect(screen.getByRole('button', { name: 'Fetch' })).toBeEnabled();
    expect(screen.queryByText(/Only YouTube video links/)).not.toBeInTheDocument();
  });

  it('removes a picked file, so another file, a photo or a link can follow', async () => {
    const api = new FakeJobsApi();
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup({ applyAccept: false });
    await user.upload(screen.getByTestId('file-input'), [video, srt]);
    expect(screen.queryByLabelText('Video link')).not.toBeInTheDocument(); // one source at a time

    await user.click(screen.getByRole('button', { name: 'Remove DJI_0002.SRT' }));
    expect(screen.getByRole('list', { name: 'Selected files' })).not.toHaveTextContent('flight log');
    await user.click(screen.getByRole('button', { name: 'Remove DJI_0002.MP4' }));
    expect(screen.queryByRole('list', { name: 'Selected files' })).not.toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:preview'); // the trimmer's copy is released
    expect(screen.getByLabelText('Video link')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Locate the camera/ })).toBeDisabled();

    await user.upload(screen.getByTestId('file-input'), photo); // the same input takes a new file
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads[0]).toMatchObject({ file: photo }));
  });

  it('shows server errors in plain words', async () => {
    const api = new FakeJobsApi();
    api.error = new ApiError('upload_too_large', 'file is larger than 1024 MB', 400);
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('file-input'), photo);
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('file is larger than 1024 MB');
  });

  it('always recognises the place when the server can, without a notice in the panel', async () => {
    const api = new FakeJobsApi();
    api.config = { ...DEMO_CONFIG, aiGeolocation: true, aiProvider: 'Anthropic Claude' };
    api.next = makeJob();
    renderWithFakes(<StartPanel />, { api });
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('file-input'), photo);
    expect(screen.queryByTestId('ai-notice')).not.toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: /AI/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Locate the camera/ }));
    await waitFor(() => expect(api.uploads[0]).toMatchObject({ allowAi: true }));
  });

  it('says so when the server has no vision model', async () => {
    renderWithFakes(<StartPanel />, { api: new FakeJobsApi() });
    expect(await screen.findByText(/not set up on this server/)).toBeInTheDocument();
  });
});
