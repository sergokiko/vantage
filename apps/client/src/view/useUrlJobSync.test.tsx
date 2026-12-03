import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';

import { FakeJobEvents, FakeJobsApi, FakeMapView } from '@/app/__mock__/fakes';
import { useSession } from '@/app/session/useSession';
import { Providers } from '@/root/Providers';

import { useUrlJobSync } from './useUrlJobSync';

const JOB = 'job_0123456789abcdef';

function renderSync(search = '') {
  window.history.replaceState(null, '', `/${search}`);
  const map = new FakeMapView();
  const deps = { api: new FakeJobsApi(), events: new FakeJobEvents(), createMapView: () => map };
  const wrapper = ({ children }: { children: ReactNode }) => <Providers deps={deps}>{children}</Providers>;
  return renderHook(
    () => {
      useUrlJobSync();
      return useSession((s) => s);
    },
    { wrapper },
  );
}

describe('useUrlJobSync', () => {
  afterEach(() => window.history.replaceState(null, '', '/'));

  it('opens the job named in the address bar', () => {
    const { result } = renderSync(`?job=${JOB}`);
    expect(result.current.jobId).toBe(JOB);
    expect(window.location.search).toBe(`?job=${JOB}`);
  });

  it('ignores an address that does not name a job, and clears it', () => {
    const { result } = renderSync('?job=../../etc/passwd');
    expect(result.current.jobId).toBeNull();
    expect(window.location.search).toBe('');
  });

  it('writes the current job into the address bar, and removes it when the job is closed', () => {
    const { result } = renderSync();
    act(() => result.current.startJob(JOB, null));
    expect(window.location.search).toBe(`?job=${JOB}`);
    act(() => result.current.reset());
    expect(window.location.search).toBe('');
  });
});
