import { act, fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FakeMapView } from '@/app/__mock__/fakes';
import { makeTrack } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { FlightDock } from './FlightDock';

describe('FlightDock', () => {
  it('plays and pauses the video', async () => {
    renderWithFakes(<FlightDock track={makeTrack(5, 1)} videoUrl="/api/media/med_1" />);
    await userEvent.click(screen.getByRole('button', { name: 'Play' }));
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Pause' }));
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
  });

  it('rides along: the map camera follows the pose at the video time', async () => {
    const map = new FakeMapView();
    renderWithFakes(<FlightDock track={makeTrack(5, 1)} videoUrl="/api/media/med_1" />, { map });
    await userEvent.click(screen.getByRole('button', { name: /Ride along/ }));
    expect(map.poseView).not.toBeNull();
    const video = screen.getByTestId<HTMLVideoElement>('flight-video');
    Object.defineProperty(video, 'currentTime', { configurable: true, value: 2.5, writable: true });
    await act(async () => {
      video.dispatchEvent(new Event('seeked'));
      await Promise.resolve();
    });
    expect(map.poseView?.ecef[0]).toBeCloseTo(4089025);
    await userEvent.click(screen.getByRole('button', { name: /Exit/ }));
    expect(map.poseView).toBeNull();
  });

  it('shows the height at the current position', () => {
    renderWithFakes(<FlightDock track={makeTrack(3, 1)} videoUrl="/v.mp4" />);
    expect(screen.getByTestId('flight-dock')).toHaveTextContent('179 m');
  });

  it('opens at the first located moment and marks each located take on the timeline', () => {
    const base = makeTrack(4, 1);
    const track = {
      ...base,
      breaks: [2],
      samples: base.samples.map((s, i) => ({ ...s, t: i < 2 ? 70 + i : 90 + i })),
    };
    renderWithFakes(<FlightDock track={track} videoUrl="/v.mp4" />);
    expect(screen.getByTestId('flight-dock')).toHaveTextContent('1:10');
    expect(screen.getAllByTestId('located-span')).toHaveLength(2);
  });

  it('says so when the video time is between located takes', async () => {
    const track = { ...makeTrack(4, 1), breaks: [2] };
    renderWithFakes(<FlightDock track={track} videoUrl="/v.mp4" />);
    const video = screen.getByTestId<HTMLVideoElement>('flight-video');
    Object.defineProperty(video, 'currentTime', { configurable: true, value: 1.5, writable: true });
    await act(async () => {
      video.dispatchEvent(new Event('seeked'));
      await Promise.resolve();
    });
    expect(screen.getByTestId('flight-dock')).toHaveTextContent('not located');
  });

  describe('with a chosen part (a flight picked out of a montage)', () => {
    const base = makeTrack(4, 1);
    const track = { ...base, samples: base.samples.map((sample, i) => ({ ...sample, t: 70 + i })) };
    const clip = { startS: 60, endS: 96 };

    it('shows only that part: its own clock and timeline', () => {
      renderWithFakes(<FlightDock track={track} videoUrl="/v.mp4" clip={clip} />);
      expect(screen.getByTestId('flight-clock')).toHaveTextContent('0:10 / 0:36'); // opens at the first fix, 70 s
      const slider = screen.getByRole('slider', { name: 'Video time' });
      expect(slider).toHaveAttribute('aria-valuemin', '60');
      expect(slider).toHaveAttribute('aria-valuemax', '96');
      const span = screen.getByTestId('located-span');
      expect(parseFloat(span.style.left)).toBeCloseTo((100 * 10) / 36, 2); // 70 s, 10 s into the part
    });

    it('stops at the end of the part, and plays again from its start', async () => {
      renderWithFakes(<FlightDock track={track} videoUrl="/v.mp4" clip={clip} />);
      const video = screen.getByTestId<HTMLVideoElement>('flight-video');
      await userEvent.click(screen.getByRole('button', { name: 'Play' }));
      video.currentTime = 96.2;
      fireEvent.timeUpdate(video);
      expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument(); // paused at the end
      expect(video.currentTime).toBe(96); // on the part's last moment, not past it
      await userEvent.click(screen.getByRole('button', { name: 'Play' }));
      expect(video.currentTime).toBe(60);
    });
  });
});
