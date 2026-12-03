# Accuracy report

Generated 2026-11-30 22:39 UTC by `apps/server/eval/run_eval.py` · tileset: ion · pin offset 150 m · focal length unknown (prior deliberately 80°).

| | value |
|---|---|
| photos evaluated | 11 (18 more without the ground truth this mode needs) |
| located automatically (accepted) | 8 (73%) |
| horizontal error, median / p90 | 12.58 m / 32.98 m |
| vertical error, median / p90 | 19.50 m / 53.65 m |
| rotation error, median / p90 | 1.89° / 5.24° |
| time per photo, median | 17.8 s |

On real photos the ground truth is the photo's own tags, so an error here is the disagreement between two noisy estimates. Horizontal: consumer GNSS, a few metres, worse where the position was rounded (Pérouges: whole arc-seconds) or placed by hand (Rovinj). Vertical: DJI altitudes are unreliable; the truth uses 3D ground + take-off-relative altitude when the absolute altitude disagrees, which is wrong when the drone took off above the ground below it (the hilltop fortress of Srebrna Góra) or when the camera stores the relative altitude as GPS altitude (the DJI Spark photos). Rotation: compass heading, a few degrees.

| photo | accepted | horizontal m | vertical m | rotation ° | FOV error ° | inliers | s | note |
|---|---|---|---|---|---|---|---|---|
| Cit_m_di_vale_de_P_rouges_-_vue_par_drone_avril_2021_-_1.JPG | no | 798.89 | 514.76 | 76.02 | 40.61 | 0 | 92.5 | not confident enough (would ask for point pairs) |
| Cit_m_di_vale_de_P_rouges_-_vue_par_drone_avril_2021_-_2.JPG | no | 561.16 | 160.28 | 81.35 | 4.62 | 21 | 95.0 | not confident enough (would ask for point pairs) |
| DJI_0123_-_Kota_Tua_Jakarta.jpg | yes | 24.34 | 17.24 | 0.34 | 1.27 | 216 | 9.8 |  |
| DJI_0124_-_Kota_Tua_Jakarta.jpg | yes | 10.66 | 23.82 | 1.36 | 0.71 | 204 | 9.7 |  |
| DJI_0127_-_Kota_Tua_Jakarta.jpg | yes | 2.98 | 21.77 | 5.52 | 1.04 | 230 | 8.6 |  |
| Malesicky_park_Prague_10_Malesice_Aerial.jpg | yes | 0.45 | 0.49 | 1.22 | 9.31 | 211 | 11.2 |  |
| Postbahnhof_Luckenwalder_Stra_e_Station_U-Bahnhof_Gleisdreieck_Berlin_Luftaufnahme-0022.jpg | yes | 3.60 | 0.30 | 1.30 | 4.04 | 109 | 18.2 |  |
| Rovinj-drone-2022.jpg | no | 118.69 | 1.36 | 37.16 | 15.26 | 28 | 85.3 | not confident enough (would ask for point pairs) |
| Srebrna_G_ra_Fortress_aerial_1.jpg | yes | 14.51 | 89.84 | 4.33 | 2.17 | 82 | 44.3 |  |
| Srebrna_G_ra_Fortress_aerial_2.jpg | yes | 20.22 | 38.13 | 5.12 | 3.73 | 46 | 17.8 |  |
| Tulsa_skyline_aerial_April_2023.jpg | yes | 53.12 | 7.17 | 2.43 | 4.81 | 304 | 10.9 |  |
