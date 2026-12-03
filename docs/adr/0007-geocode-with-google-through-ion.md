# 7. Geocode with Google, through Cesium ion when the key is browser-only; streets are not anchors

- **Status:** accepted (from a real drone photo of the Church of Sts. Olha and Elizabeth, Lviv)
- **Context:**
  - Claude named the church correctly (0.93). The 3D search still ran 4.9 km away, found 37
    matches at best, and asked for point pairs.
  - Google Geocoding refused the development key, which is restricted to HTTP referrers, so every
    name went to OpenStreetMap Nominatim. Nominatim matches only when every word of the query is in
    a name. Its church is "Church of St. Olha and Elizabeth"; the model wrote "Sts." and a romanised
    Ukrainian name ("Kostel sviatykh Olhy i Yelyzavety"). Zero hits for every spelling.
  - The model had also named Horodotska Street. Nominatim splits streets into short pieces and
    returned one 4.9 km from the church. Its box was small, so it counted as a precise point and
    became the anchor.
  - Google's geocoder, reached through Cesium ion with the token the 3D tiles already use, found the
    church under all three spellings. It framed Horodotska Street in a 4.6 km box.
- **Decision:**
  - The `auto` geocoder asks Google with the server key, then Google through ion
    (`/v1/geocode/search?geocoder=google`), then Nominatim.
  - The chain moves on when a geocoder finds nothing, not only when it refuses.
  - ion's hits carry only a box: one reaching up to 500 m from its centre counts as a landmark
    (the church: 178 m, Charles Bridge: 293 m), a larger one as an area.
  - A Nominatim street (class `highway`, place rank 26–27) is an area at least 2 km across,
    whatever its box says. Squares (`place/square`) and stops (rank 30) keep their own size.
- **Consequences:**
  - The Lviv photo anchors on the church and matches automatically (157 verified matches, 3.3 px).
  - Geocoding with Google tiles on screen now uses Google's geocoder whenever either key route
    works, which is what Google's terms ask for.
  - Each job makes a few more ion requests: one per name variant and city, a handful in total.
  - A street the model names is context for the region prompt, never an anchor.
  - Without a Google key or ion token, loose spellings still miss, and the app asks instead.
