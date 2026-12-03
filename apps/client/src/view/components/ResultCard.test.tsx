import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeMapView } from '@/app/__mock__/fakes';
import { makeEstimate, makeJob, makeTrack } from '@/domain/__mock__/fixtures';
import type { LocalizationResult } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { ResultCard } from './ResultCard';

const photoResult: LocalizationResult = {
  photo: makeEstimate({ quality: { inliers: 214, reprojectionPx: 1.3, coverage: 0.4, uncertaintyM: null } }),
  track: null,
  warnings: ['absolute and relative altitudes disagree'],
  attributions: ['Google'],
};

describe('ResultCard', () => {
  it('shows where the camera was, how high and how sure we are', () => {
    renderWithFakes(
      <ResultCard job={makeJob({ status: 'done', artifacts: { overlay: '/a.jpg' } })} result={photoResult} />,
    );
    expect(screen.getByTestId('coordinates')).toHaveTextContent('48.200000° N');
    expect(screen.getByText('179.0 m')).toBeInTheDocument(); // above ground
    expect(screen.getByTestId('confidence')).toHaveTextContent('From GPS metadata · high confidence');
    expect(screen.getByText('absolute and relative altitudes disagree')).toBeInTheDocument();
    expect(screen.getByText('214 matched points')).toBeInTheDocument();
    expect(screen.getByText('3D data: Google')).toBeInTheDocument();
  });

  it('flies to the drone and switches to the drone view', async () => {
    const map = new FakeMapView();
    renderWithFakes(<ResultCard job={makeJob({ status: 'done' })} result={photoResult} />, { map });
    await userEvent.click(screen.getByRole('button', { name: /Fly to drone/ }));
    expect(map.flights).toEqual(['estimate']);
    const toggle = screen.getByRole('button', { name: /View from drone/ });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-pressed', 'true');
  });

  it('summarises a flight track', () => {
    renderWithFakes(
      <ResultCard
        job={makeJob({ status: 'done' })}
        result={{ photo: null, track: makeTrack(5), warnings: [], attributions: [] }}
      />,
    );
    expect(screen.getByText('Flight start')).toBeInTheDocument();
    expect(screen.getByText('5 positions')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /View from drone/ })).not.toBeInTheDocument();
  });
});

describe('ResultCard actions', () => {
  it('copies the coordinates', async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    renderWithFakes(<ResultCard job={makeJob({ status: 'done' })} result={photoResult} />);
    await user.click(screen.getByRole('button', { name: /Copy/ }));
    expect(writeText).toHaveBeenCalledWith('48.2000000, 16.3700000');
    expect(await screen.findByRole('button', { name: /Copied/ })).toBeInTheDocument();
  });

  it('exports KML', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderWithFakes(<ResultCard job={makeJob({ status: 'done' })} result={photoResult} />);
    await userEvent.click(screen.getByRole('button', { name: /Export/ }));
    await userEvent.click(screen.getByRole('button', { name: /KML/ }));
    expect(click).toHaveBeenCalled();
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it('explains the pose with the debug images', async () => {
    renderWithFakes(
      <ResultCard
        job={makeJob({ status: 'done', artifacts: { overlay: '/o.jpg', matches: '/m.jpg' } })}
        result={photoResult}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: /Why this pose/ }));
    expect(await screen.findByRole('dialog')).toHaveTextContent('214 consistent matches');
    await userEvent.click(screen.getByRole('tab', { name: 'Matches' }));
    expect(screen.getByAltText('Matches')).toHaveAttribute('src', '/m.jpg');
  });

  it('reports the error against demo ground truth', async () => {
    const { useSession } = await import('@/app/session/useSession');
    function WithTruth() {
      const start = useSession((s) => s.startJob);
      return (
        <>
          <button type="button" onClick={() => start('job_1', null, { lat: 48.2, lon: 16.37, height: 345 })}>
            truth
          </button>
          <ResultCard job={makeJob({ status: 'done' })} result={photoResult} />
        </>
      );
    }
    renderWithFakes(<WithTruth />);
    await userEvent.click(screen.getByRole('button', { name: 'truth' }));
    expect(screen.getByTestId('truth-error')).toHaveTextContent('0.0 m horizontal, 5.0 m vertical');
  });
});
