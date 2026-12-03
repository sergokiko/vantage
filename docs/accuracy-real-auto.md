# Accuracy report

Generated 2026-12-01 20:31 UTC by `apps/server/eval/run_eval.py` · tileset: ion, place recognised automatically (vision model + geocoding) · focal length unknown (prior deliberately 80°).

| | value |
|---|---|
| photos evaluated | 29 |
| located automatically (accepted) | 11 (38%) |
| … the model was sure of the place | 10 |
| … the model was unsure; its likeliest landmark matched | 1 |
| horizontal error, median / p90 | 4.16 m / 22.55 m |
| vertical error, median / p90 | 26.30 m / 109.00 m |
| rotation error, median / p90 | 1.36° / 2.48° |
| time per photo, median | 40.8 s |

On real photos the ground truth is the photo's own tags, so an error here is the disagreement between two noisy estimates. Horizontal: consumer GNSS, a few metres, worse where the position was rounded (Pérouges: whole arc-seconds) or placed by hand (Rovinj). Vertical: DJI altitudes are unreliable; the truth uses 3D ground + take-off-relative altitude when the absolute altitude disagrees, which is wrong when the drone took off above the ground below it (the hilltop fortress of Srebrna Góra) or when the camera stores the relative altitude as GPS altitude (the DJI Spark photos). Rotation: compass heading, a few degrees.

| photo | accepted | horizontal m | vertical m | rotation ° | FOV error ° | inliers | s | note |
|---|---|---|---|---|---|---|---|---|
| Aerial_Asprela_1_.jpg | yes | 22.55 | 109.00 | — | 0.88 | 203 | 50.1 |  anchor: Faculdade de Economia da Universidade do Porto (unsure; tried first) |
| Aerial_Asprela_3_.jpg | yes | 21.19 | 111.79 | — | 1.66 | 225 | 44.6 |  anchor: Faculdade de Desporto da Universidade do Porto |
| Aerial_view_of_Birmensdorf.jpg | no | — | — | — | — | 0 | 20.1 | would ask: Bezirk Dielsdorf, model estimate: Swiss suburban town centre in the Zurich Unterland (possibly Dielsdorf), Bassersdorf |
| Alte_Mensa_1.jpg | no | — | — | — | — | 0 | 23.8 | would ask: Technische Universität Dresden StartupCube, Dresden, model estimate: Technische Universität Dresden campus (Südvorstadt), historic institute building with curved entrance stairs |
| Atenska_Warsaw_2022_aerial_south.jpg | no | 17199.68 | 791.61 | — | 45.95 | 17 | 118.3 | not confident enough (would ask for point pairs) anchor: Osiedle (unsure; tried first) |
| Bay_Bridge_2022.jpg | yes | 1.50 | 8.69 | — | 8.52 | 228 | 99.5 |  anchor: Pier 14 |
| Boston_skyline_aerial_2.jpg | no | 1385.07 | 789.87 | — | 19.81 | 26 | 123.0 | not confident enough (would ask for point pairs) anchor: 200 Clarendon |
| Cit_m_di_vale_de_P_rouges_-_vue_par_drone_avril_2021_-_1.JPG | no | 1273.89 | 408.56 | 141.91 | 10.42 | 20 | 122.5 | not confident enough (would ask for point pairs) anchor: Place de la Halle |
| Cit_m_di_vale_de_P_rouges_-_vue_par_drone_avril_2021_-_2.JPG | no | 1360.78 | 1674.73 | 42.94 | 30.88 | 13 | 124.3 | not confident enough (would ask for point pairs) anchor: Église forteresse Sainte-Marie-Madeleine |
| DJI_0123_-_Kota_Tua_Jakarta.jpg | yes | 11.34 | 26.30 | 0.54 | 0.44 | 226 | 33.2 |  anchor: Taman Fatahillah |
| DJI_0124_-_Kota_Tua_Jakarta.jpg | yes | 10.57 | 28.81 | 1.29 | 1.16 | 210 | 27.9 |  anchor: Museum Sejarah Jakarta |
| DJI_0127_-_Kota_Tua_Jakarta.jpg | no | 1980.85 | 34.06 | 117.73 | 0.39 | 27 | 158.0 | not confident enough (would ask for point pairs) anchor: Jalan Pangeran Jayakarta |
| Deutsches_Technikmuseum_Berlin_Lokschuppen_Luftaufnahme-0077.jpg | no | 571.61 | 375.59 | — | 28.10 | 20 | 117.8 | not confident enough (would ask for point pairs) anchor: Deutsches Technikmuseum (unsure; tried first) |
| Gda_sk_ul._D_ugi_Targ_2.jpg | yes | 3.62 | 22.53 | — | 8.83 | 251 | 29.3 |  anchor: Muzeum Narodowe w Gdańsku o/Zielona Brama |
| Hector_building_Warsaw_2025_aerial_top.jpg | no | — | — | — | — | 0 | 13.8 | would ask: Biblioteka Narodowa, model estimate: Office/industrial building with rooftop solar panels beside a canal and allotment gardens |
| Jane_M._Byrne_Interchange_4-1-22.jpg | yes | 1.69 | 8.10 | — | 9.13 | 302 | 40.8 |  anchor: Jane Byrne Interchange |
| Lombard_St._San_Francisco_CA.jpg | yes | 1.32 | 20.39 | — | 4.11 | 212 | 84.7 |  anchor: Lombard Street |
| Luftaufnahme_H_rsaalzentrum.jpg | no | 631.03 | 290.04 | — | 24.38 | 17 | 110.7 | not confident enough (would ask for point pairs) anchor: Bergstraße |
| Malesicky_park_Prague_10_Malesice_Aerial.jpg | no | — | — | — | — | 0 | 24.0 | would ask: park Přátelství, Národní knihovna České republiky, model estimate: Revitalised housing-estate park among panel blocks (possibly Park Přátelství, Prosek) |
| Most_Grunwaldzki_Wroclaw_2024_aerial.jpg | yes | 4.16 | 101.51 | — | 5.86 | 219 | 26.3 |  anchor: most Grunwaldzki |
| Osiedle_Emilia_Warsaw_2022_aerial_2.jpg | no | 1351.30 | 1126.35 | — | 24.03 | 18 | 133.5 | not confident enough (would ask for point pairs) anchor: Rondo 1 |
| Postbahnhof_Luckenwalder_Stra_e_Station_U-Bahnhof_Gleisdreieck_Berlin_Luftaufnahme-0022.jpg | yes | 3.03 | 0.21 | 1.43 | 3.73 | 113 | 37.6 |  anchor: Deutsches Technikmuseum |
| Rovinj-drone-2022.jpg | no | 441.36 | 91.78 | 138.88 | 43.44 | 33 | 149.0 | not confident enough (would ask for point pairs) anchor: crkva svete Eufemije |
| Saint_Mary_of_the_Assumption_Church_aerial_view_1.jpg | no | — | — | — | — | 0 | 20.4 | would ask: Gary, model estimate: Former Catholic church and school complex (Art Deco limestone-front church with domed bell tower), East Chicago |
| Sedesowce_Wroclaw_2024_aerial.jpg | no | — | — | — | — | 0 | 18.9 | would ask: plac Grunwaldzki, Manhattan, Wrocław |
| Srebrna_G_ra_Fortress_aerial_1.jpg | yes | 29.85 | 81.90 | 2.92 | 6.16 | 74 | 40.8 |  anchor: Twierdza Srebrna Góra |
| Srebrna_G_ra_Fortress_aerial_2.jpg | no | 15.09 | 37.71 | 2.38 | 4.51 | 43 | 32.4 | not confident enough (would ask for point pairs) anchor: Twierdza Srebrna Góra |
| Tulsa_skyline_aerial_April_2023.jpg | no | 49.86 | 2.46 | 2.35 | 5.14 | 314 | 35.5 | not confident enough (would ask for point pairs) anchor: BOK Tower |
| Wien_-_Donauinsel_mit_den_Donaubr_cken.JPG | no | 5332.28 | 50.87 | — | 89.45 | 28 | 118.7 | not confident enough (would ask for point pairs) anchor: Donauturm |
