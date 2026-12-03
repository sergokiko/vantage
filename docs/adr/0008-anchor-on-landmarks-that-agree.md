# 8. Anchor on the landmark the camera is aimed at, backed by others that agree

- **Status:** accepted (from a real drone photo over Central, Hong Kong)
- **Context:**
  - Claude described the scene well: "Central and Mid-Levels skyline looking west toward Sheung
    Wan and Sai Ying Pun", 0.8. That description is no geocodable name, so the anchor came from
    the landmarks it listed.
  - Of those, only the first three were geocoded (a limit set for OpenStreetMap's 1 request/s).
    They included Victoria Peak and Victoria Harbour, both visible but far behind the city. The Peak
    geocoded first and became the anchor, 1.3 km from the camera. No viewpoint around it matched
    (0 verified matches).
  - Asked again, the model also named the Entertainment Building (56 m from the camera's
    approximate position), The Centrium and Lan Kwai Fong, all within 250 m of each other.
    The Peak and the harbour stood alone, 1.3 and 2.2 km away.
- **Decision:**
  - The prompt asks for landmarks in order, the one the camera is aimed at (nearest the centre
    of the picture) first, and to leave out mountains, hills, water, districts and streets. The
    distance hint is defined as the distance to that first landmark.
  - Up to five landmarks per place are geocoded.
  - A landmark *agrees* when another landmark of the same place, or the model's own coordinates
    for it, lies within 600 m. The same point found under two names does not count.
  - Among landmarks of equal confidence, the model's order stands, except that one that agrees
    with nothing yields to ones that do. The first landmark keeps the anchor whenever anything
    agrees with it, as Charles Bridge does with the towers at its ends.
  - The timeline records the landmarks the model listed.
- **Consequences:**
  - The Hong Kong photo anchors on the Entertainment Building and matches automatically (212
    verified matches, 3.3 px, 67% of the picture covered). The Lviv church photo (ADR 7) is
    unchanged: 157 matches.
  - With OpenStreetMap as the only geocoder, a job may wait a few seconds longer: up to five
    names per place at one request per second.
  - A model that names one wrong landmark and nothing else still misleads the search. The 3D
    matching then fails, and the app asks.
