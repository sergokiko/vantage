# 9. Detect a flat 3D map and say so

- **Status:** accepted (from a real drone photo over Lviv's Old Town)
- **Context:**
  - The photo anchored correctly on the Dominican Church, but none of the 205 viewpoints
    matched. Neither did 600 more placed densely around the right spot: at most 60 verified
    matches, and none survived re-rendering.
  - The finest tiles Google serves for Lviv are an aerial photo draped over the terrain. Within
    150 m of the church the mesh has about 4,600 vertices and 22 m of terrain relief, with no
    towers. Hong Kong's Central has about 670,000 vertices there. Kyiv's Maidan is as flat as Lviv.
  - A steep view can still match such a map: a photo of a Lviv church taken looking down did
    (157 verified matches). A view across a skyline cannot: its facades and towers are not in
    the map.
  - Clicking point pairs on tower tops, as the pairing question asked, would pair a real tower
    top with a picture of it lying on the street.
- **Decision:**
  - Before searching from an anchor, render the 300 m around it straight down (64 × 64
    samples, through the existing render-and-lift port) and measure how far the surface rises
    above the lowest point within ~40 m (90th percentile). A plane fit was tried first and failed:
    hills and a polder came out "rough".
  - Below 4.5 m the reference is flat. Measured: Lviv 1.2 and 2.7 m, Kyiv 2.4 m; modelled places
    8 m (Pérouges) to 108 m (Hong Kong).
  - On a flat reference the timeline says so, the search still runs, and the pairing question
    asks for street-level spots, not roofs or tower tops. It offers no pre-filled pairs: the
    failed match's features are mostly roofs and towers.
- **Consequences:**
  - A failure in such a city is explained, not left as "not sure".
  - The check costs one small render per search.
  - A modelled area that is genuinely flat around the anchor, such as a harbour or fields, is also
    reported as flat. That is literally true, and matching there is weak anyway.
  - Locating shallow views in these cities needs other reference data, such as OpenStreetMap
    building heights or licensed meshes.
