import { useState } from 'react';

import type { AppDeps } from '@/app/deps';
import { LazyCesiumMapView } from '@/i12e/cesium/LazyCesiumMapView';
import { HttpJobsApi } from '@/i12e/http/HttpJobsApi';
import { SseJobEvents } from '@/i12e/sse/SseJobEvents';
import { App } from '@/view/App';

import { Providers } from './Providers';

/** Composition root: the one place that picks adapters for the app's ports. */
export function createDeps(baseUrl = ''): AppDeps {
  return {
    api: new HttpJobsApi(baseUrl),
    events: new SseJobEvents(baseUrl),
    createMapView: () => new LazyCesiumMapView(),
  };
}

export function AppRoot() {
  const [deps] = useState(() => createDeps());
  return (
    <Providers deps={deps}>
      <App />
    </Providers>
  );
}
