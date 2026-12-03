import { render } from '@testing-library/react';
import type { ReactElement } from 'react';

import { FakeJobEvents, FakeJobsApi, FakeMapView } from '@/app/__mock__/fakes';
import { Providers } from '@/root/Providers';

import { MapContext } from '../MapContext';
import { TooltipProvider } from '../ui/Tooltip';

/** Renders UI with fake ports behind every dependency. */
export function renderWithFakes(
  ui: ReactElement,
  { api = new FakeJobsApi(), events = new FakeJobEvents(), map = new FakeMapView() } = {},
) {
  const deps = { api, events, createMapView: () => map };
  const result = render(
    <Providers deps={deps}>
      <TooltipProvider>
        <MapContext.Provider value={{ view: map, ready: true }}>{ui}</MapContext.Provider>
      </TooltipProvider>
    </Providers>,
  );
  return { ...result, api, events, map };
}
