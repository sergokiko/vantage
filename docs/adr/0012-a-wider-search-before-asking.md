# 12. A second, wider search before asking the user

- **Status:** accepted
- **Context:**
  - The first search trusts the vision model's description of the camera: direction, distance,
    height and lens. Real errors seen: direction 15–25° off, distance up to 35% off, lens 35–40°
    for 23–24°.
  - ADR 11 widened the first search to cover those (an arc of ±32°, 0.75–1.35× the distance). A
    worse guess, or none, still ended in the point-pairing question. Users found that question the
    hardest part of the app.
  - Viewpoints cost CPU time, not money. A second vision-model call would cost money and give
    similarly rough numbers.
- **Decision:**
  - When the first search's best pose is not accepted, search again before asking. Up to 240
    viewpoints go all round the landmark (every 15°), at 0.5–2× the model's distance (300 m to
    2.4 km without one). Lenses: the model's, the photo's own, and zoomed-in 45° and 28°. Each is
    aimed at the landmark, likeliest first (near the model's direction, distance and lens).
  - The better of the two results is kept, and the timeline says "searching wider".
  - Not for a GPS check (a known pose), and not on a flat 3D map (ADR 9), where 600 viewpoints
    around the right spot did not match a skyline view.
- **Consequences:**
  - The London Eye photo, with its hints made much worse (direction 73° off, half the distance,
    60° lens), is found 52 viewpoints into the wider search: 274 matches, 55 s in all.
  - A photo that cannot be located takes up to about a minute longer before the question.
