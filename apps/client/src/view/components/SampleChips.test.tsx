import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import type { Sample } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { SampleChips } from './SampleChips';

const sample: Sample = {
  id: 'video-srt',
  title: 'Flight video + log',
  description: 'video with an SRT',
  files: ['/api/demo/DJI_0002.MP4', '/api/demo/DJI_0002.SRT'],
  truth: null,
};

describe('SampleChips', () => {
  it('downloads the sample files and hands them over', async () => {
    const fetchMock = vi.fn((url: string) =>
      Promise.resolve({ ok: true, blob: () => Promise.resolve(new Blob([url], { type: 'video/mp4' })) }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const onPick = vi.fn();
    renderWithFakes(<SampleChips samples={[sample]} onPick={onPick} disabled={false} />);
    await userEvent.click(screen.getByTestId('sample-video-srt'));
    await waitFor(() => expect(onPick).toHaveBeenCalledTimes(1));
    const [files] = onPick.mock.calls[0] as [File[]];
    expect(files.map((f) => f.name)).toEqual(['DJI_0002.MP4', 'DJI_0002.SRT']);
    vi.unstubAllGlobals();
  });

  it('says so when a sample cannot be loaded', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve({ ok: false })),
    );
    renderWithFakes(<SampleChips samples={[sample]} onPick={vi.fn()} disabled={false} />);
    await userEvent.click(screen.getByTestId('sample-video-srt'));
    expect(await screen.findByRole('alert')).toHaveTextContent('could not load the sample');
    vi.unstubAllGlobals();
  });

  it('renders nothing without samples', () => {
    const { container } = renderWithFakes(<SampleChips samples={[]} onPick={vi.fn()} disabled={false} />);
    expect(container).toBeEmptyDOMElement();
  });
});
