import { useEffect } from 'react';

import { useSession } from '@/app/session/useSession';

const JOB_ID = /^job_[0-9a-f]{16}$/;

/** Keeps ?job=<id> in the address bar, so a refresh (or a shared link) restores the job. */
export function useUrlJobSync(): void {
  const jobId = useSession((s) => s.jobId);
  const startJob = useSession((s) => s.startJob);

  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get('job');
    if (fromUrl && JOB_ID.test(fromUrl)) startJob(fromUrl, null);
  }, [startJob]);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (jobId) url.searchParams.set('job', jobId);
    else url.searchParams.delete('job');
    window.history.replaceState(null, '', url);
  }, [jobId]);
}
