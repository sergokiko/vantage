import { fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect } from 'react';

import { FakeMapView } from '@/app/__mock__/fakes';
import { useSession } from '@/app/session/useSession';
import { makeEstimate } from '@/domain/__mock__/fixtures';

import { renderWithFakes } from '../__mock__/render';
import { DroneViewOverlay } from './DroneViewOverlay';

function Harness() {
  const setDroneView = useSession((s) => s.setDroneView);
  const on = useSession((s) => s.droneView);
  useEffect(() => setDroneView(true), [setDroneView]);
  return (
    <>
      <span data-testid="state">{on ? 'on' : 'off'}</span>
      <DroneViewOverlay estimate={makeEstimate()} photoUrl="/api/media/med_1" />
    </>
  );
}

describe('DroneViewOverlay', () => {
  it('puts the map camera at the pose and lays the photo over it', () => {
    const map = new FakeMapView();
    renderWithFakes(<Harness />, { map });
    expect(map.poseView).not.toBeNull();
    const img = screen.getByAltText(/Your photo/);
    expect(img).toHaveAttribute('src', '/api/media/med_1');
    expect(img.style.opacity).toBe('0.6');
  });

  it('switches to a swipe comparison', async () => {
    renderWithFakes(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: /Swipe/ }));
    const img = screen.getByAltText(/Your photo/);
    expect(img.style.opacity).toBe('1');
    expect(img.style.clipPath).toContain('inset');
  });

  it('exits with Escape', () => {
    renderWithFakes(<Harness />);
    expect(screen.getByTestId('state')).toHaveTextContent('on');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.getByTestId('state')).toHaveTextContent('off');
  });
});
