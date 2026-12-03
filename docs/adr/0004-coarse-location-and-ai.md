# 4. Coarse location: trust geocodable landmarks, ask otherwise

- **Status:** accepted
- **Context:** A vision LLM can often name the city or landmark in an aerial photo. The coordinates
  it states directly are often kilometres off, and the 3D search needs an anchor within a few hundred
  metres.
- **Decision:**
  - Ask Claude (`claude-opus-5-5`, structured output via `messages.parse`, effort `high`, server-side
    refusal fallback) for places, **specific geocodable landmark names**, visible text and camera
    hints.
  - Geocode the names (Google Geocoding, falling back to Nominatim; Google through Cesium ion added
    in between by ADR 7; which landmark anchors: ADR 8). Only geocoded landmarks that
    agree with other clues (the user's hint, the video title) anchor the search automatically.
  - Otherwise ask the user to pick a place or drop a pin.
  - AI is opt-in per job, and the provider is disclosed in the UI (superseded by ADR 6: always on
    when the server has a key).
  - Video titles and descriptions are passed as untrusted clues.
- **Consequences:**
  - Wrong automatic guesses are rare.
  - The fallback costs one click.
  - The app still works without an AI key.
