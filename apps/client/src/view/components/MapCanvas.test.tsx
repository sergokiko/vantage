import { screen } from '@testing-library/react';

import { FakeMapView } from '@/app/__mock__/fakes';
import { MapLoadError } from '@/app/port/MapView';
import type { TilesetConfig } from '@/domain/model';

import { renderWithFakes } from '../__mock__/render';
import { MapCanvas } from './MapCanvas';

const ion: TilesetConfig = { kind: 'ion', ionToken: 'token', url: null, googleApiKey: null };

describe('MapCanvas', () => {
  it('says why the 3D map could not load instead of blaming the key', async () => {
    const map = new FakeMapView();
    map.mount.mockRejectedValueOnce(
      new MapLoadError('rate_limited', "Google's 3D tiles are rate-limited right now."),
    );
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    renderWithFakes(<MapCanvas tileset={ion} onReady={() => undefined} />, { map });
    expect(await screen.findByText(/rate-limited right now/)).toBeInTheDocument();
    expect(screen.queryByText(/Check the tiles API key/)).not.toBeInTheDocument();
  });
});
