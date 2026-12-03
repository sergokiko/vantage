import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';

import { makeJob } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { JobPanel } from './JobPanel';
import { StartPanel } from './StartPanel';

beforeAll(() => {
  URL.createObjectURL = vi.fn(() => 'blob:video');
  URL.revokeObjectURL = vi.fn();
});

/** Pretend to be a phone (or not) for useNarrowScreen. */
function screenWidth(narrow: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: narrow,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

afterEach(() => screenWidth(false));

describe('the side panel', () => {
  it('folds away to show the map, and comes back from a tab that says what is going on', async () => {
    renderWithFakes(<StartPanel />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(screen.queryByRole('heading', { name: 'Find where it was shot' })).not.toBeInTheDocument();
    const tab = screen.getByTestId('panel-tab');
    expect(tab).toHaveTextContent('Find where it was shot');
    await user.click(tab);
    expect(screen.getByRole('heading', { name: 'Find where it was shot' })).toBeInTheDocument();
  });

  it('labels a folded job with its file and status', async () => {
    renderWithFakes(<JobPanel job={makeJob({ status: 'running' })} />);
    await userEvent.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(screen.getByTestId('panel-tab')).toHaveTextContent('Working · DJI_0001.JPG');
  });

  it('comes back by itself when the job needs the user (here: it failed)', async () => {
    function Job() {
      const [job, setJob] = useState(makeJob({ status: 'running' }));
      return (
        <>
          <button
            type="button"
            onClick={() => setJob(makeJob({ status: 'failed', error: { code: 'x', message: 'no luck' } }))}
          >
            fail
          </button>
          <JobPanel job={job} />
        </>
      );
    }
    renderWithFakes(<Job />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(screen.getByTestId('panel-tab')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'fail' }));
    expect(screen.queryByTestId('panel-tab')).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('no luck');
  });
});

describe('on a phone', () => {
  it('is a bottom sheet with a grabber, and the trimmer sits in it next to "Locate the camera"', async () => {
    screenWidth(true);
    renderWithFakes(<StartPanel />);
    const user = userEvent.setup();
    expect(screen.getByText('Choose a photo or video')).toBeInTheDocument(); // nothing to drag on a phone
    await user.upload(
      screen.getByTestId('file-input'),
      new File(['mp4'], 'flight.mp4', { type: 'video/mp4' }),
    );
    expect(screen.getByTestId('panel')).toContainElement(screen.getByTestId('video-trimmer'));
    expect(screen.getByRole('button', { name: /Locate the camera/ })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(screen.getByTestId('panel-tab')).toHaveTextContent('Find where it was shot');
  });
});
