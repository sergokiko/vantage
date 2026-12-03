# 6. Recognise places whenever possible; place the first viewpoints from the model's hints

- **Status:** accepted (from a real photo of Charles Bridge, Prague)
- **Context:**
  - A drone screenshot of Charles Bridge went straight to "drop a pin". It was uploaded with the
    AI switch off, so nothing looked at the picture, and the timeline said only "not sure where
    this is".
  - With AI on, Claude named the bridge (0.97) and also gave the camera heading (185°; the solved
    pose says 187°), the height (70 m; 73 m), the distance to the subject and 11 visible landmarks.
    The 3D search used only one of these: the bridge's geocoded point. That point is the bridge's
    far end, outside the picture. Every candidate camera looked at it, so none matched.
  - Started from roughly the right place, the same matcher converged to one pose from three
    starting points 50–100 m apart (235 inliers, 3 px).
- **Decision:**
  - Recognition is not a user switch. It runs whenever the server has a key and the file has no
    usable GPS. The upload panel and the privacy note say which provider receives up to 4 frames.
    The API keeps `allowAi` (default on) for clients that must not send images.
  - When nothing recognised the place, the timeline says why: no key on the server, AI off for
    this file, or the model did not answer.
  - The model's camera hints and every landmark it named that geocoded go to the 3D search
    (`ViewHints`). About 45 cameras are placed from them before the usual rings:
    - facing the model's heading;
    - that far short of the subject;
    - shifted sideways until the landmarks it saw have a median bearing straight ahead, which is
      robust to one landmark geocoded somewhere else;
    - with small heading, pitch and position variations.
- **Results:**
  - The Charles Bridge photo: matched among the first 12 viewpoints, accepted with 226 inliers at
    2.9 px. The whole job took 34 s.
  - A synthetic case with the anchor 56° outside the view: found within the hinted cameras, versus
    60 ring viewpoints without hints.
  - When the hints are wrong, the rings still follow. A wrong heading costs about 10 s, not the
    answer.
