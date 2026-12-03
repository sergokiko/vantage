# 5. Confirm promising viewpoints by re-rendering; judge refinements on their own terms

- **Status:** accepted (from benchmark results)
- **Context:** Ranking every candidate viewpoint by verified matches was slow: up to 90 s on CPU.
  Stopping early on a lower count let repetitive facades fool the search: one case was 686 m off.
  Separately, a refinement round was discarded whenever it had fewer inliers than the search pool,
  even though it was more accurate (4.1 m → 0.24 m).
- **Decision:**
  - Stop the search early only on a strong verified viewpoint, or on a promising one that is
    **confirmed**: solve its pose, re-render from it, re-match, and require a tight fit (≤ 2 px).
  - Reject physically implausible poses (rolled, underground, far away).
  - Accept a refinement when it has enough inliers and does not fit worse, not when it beats the
    pooled count.
- **Results:**
  - On the four golden cases, errors went from 0.04–4.8 m to 0.11–0.41 m, and time per photo went
    from 3–92 s to 4–13 s.
  - The synthetic benchmark located 20/20 photos (median 1.2 m).
