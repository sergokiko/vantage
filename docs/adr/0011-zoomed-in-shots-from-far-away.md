# 11. Search zoomed-in shots from far away with the model's lens and distance

- **Status:** accepted (from a real sunset photo of the City of London, and a drone video of it)
- **Context:**
  - The photo was recognised correctly and anchored on the Gherkin. Then 205 viewpoints gave
    0 verified matches. The video's best match implied an impossible 114° lens.
  - The camera was 2.0 km north-east of the Gherkin with a 24° lens, a skyline shot zoomed in.
  - The search was built for drones near their subject:
    - candidates rendered at the photo's lens prior (24 mm equivalent, ~78° here);
    - the lens solver's range starting at 40°;
    - 3D tiles loaded 1.25 km around the anchor;
    - solved cameras farther out rejected.
  - Rendered from the right place with the right lens, the photo gave 402 verified matches. The
    sunset, the haze and the video compression were not the problem.
- **Decision:**
  - The vision model also estimates the horizontal field of view. A value outside 5–140° is dropped.
  - The viewpoints placed from the model's hints are rendered at that lens. If it differs from
    the photo's prior by more than 25%, the same viewpoints follow at the prior lens, in case the
    estimate is wrong. Where those far or narrow cameras go: see the addendum.
  - A far shot (the model's distance ≥ 800 m) with no lens given is assumed zoomed in, at 30°.
  - The 3D reference loads, and a camera may stand, up to twice the model's distance (at most
    6 km) from the anchor. The lens solver tries 15–110°.
- **Consequences:**
  - The London photo matches in 21 s: 225 verified matches, 3.0 px, a 23.5° lens.
  - A larger area costs little: London within 5 km is 1,057 tiles against 798 within 1.25 km,
    because far tiles are coarse.
  - With a lens estimate far from the truth, the extra viewpoints cost about 30 s more before the
    usual rings run.
  - Without a usable lens estimate a zoomed-in shot still fails. The result depends on the model
    judging the lens.

## Addendum: an arc around the subject, and a looser confirmation for strong matches

- **Context:** A sunset view of the London Eye failed although recognised (0.97). The model's
  heading was 23° off (250 for 227), which at 1.8 km put the suggested cameras ~760 m to the side.
  Turning them in place swings a narrow view off the subject. The City photo's heading was 19° off.
  Separately, viewpoints at the right place were re-rendered to 146–151 verified matches but not
  confirmed, at 3–4 px against the 2 px limit of ADR 5.
- **Decision:**
  - Far (≥ 600 m) or narrow (≤ 45°) shots get cameras on an arc around the point the model's view
    is aimed at: every 8° up to 32° either way, at its distance, 25% nearer and 35% farther, two
    pitches, each aimed at that point. Near, wide shots keep the placement that found Charles Bridge.
  - A confirmation may fit up to 4 px when re-rendering gives at least twice the early-stop count.
  - A final solve with fewer inliers than the minimum is no pose: the best viewpoint's matches
    alone are tried before giving up, instead of reporting an "initial pose" with 0 inliers.
- **Consequences:**
  - The London Eye photo matches in 18 s (282 matches), and the City photo in 16 s, down from 64 s.
  - The synthetic benchmark still locates 20/20 (median 0.22 m, 0.07°, 4.9 s per photo). Those
    numbers also reflect a fix to the benchmark itself: its cameras flew 171 m higher than intended
    (the city's ground height was added twice), and its recorded take-off altitude disagreed with
    that, which made the benchmark's own "true" altitude 171 m wrong.
