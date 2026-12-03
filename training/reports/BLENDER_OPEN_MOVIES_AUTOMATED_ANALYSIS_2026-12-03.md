# Ella Blender Open Movies — Automated Analysis

Date: 2026-12-03
Branch: feature/ella-cinematic-engine-lab

## Run outcome

- Decision: PASS_AUTOMATED_CONTENT_STATISTICS_READY_FOR_DATASET_TRIAGE
- Films found/analyzed: 8/8
- Sample resolution: 160x90 grayscale
- Target interval: 2 seconds, capped at 120 samples per film
- Training started: no
- Model weights changed: no
- Extra model downloads: no
- Video generation started: no

## Results

| File | Film | Duration (s) | Samples | Estimated cuts | Cuts/min | Mean frame change | P90 frame change | Entropy (bits) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| blender_open_01.mp4 | Big Buck Bunny | 596.57 | 120 | 28 | 2.82 | 0.1842 | 0.2995 | 4.038 |
| blender_open_02.mp4 | Sintel | 888.09 | 120 | 17 | 1.15 | 0.1402 | 0.2611 | 3.296 |
| blender_open_03.mp4 | Tears of Steel | 734.22 | 120 | 7 | 0.57 | 0.1562 | 0.2192 | 3.560 |
| blender_open_04.mp4 | Spring | 464.17 | 120 | 14 | 1.81 | 0.0928 | 0.1401 | 3.221 |
| blender_open_05.mp4 | Agent 327: Operation Barbershop | 231.55 | 116 | 8 | 2.07 | 0.0986 | 0.1461 | 3.261 |
| blender_open_06.mp4 | Sprite Fright | 629.89 | 120 | 8 | 0.76 | 0.0837 | 0.1303 | 2.774 |
| blender_open_07.mp4 | Charge | 262.75 | 120 | 6 | 1.37 | 0.0624 | 0.1084 | 2.814 |
| blender_open_08.mp4 | Caminandes 3: Llamigos | 150.14 | 75 | 13 | 5.20 | 0.1663 | 0.3049 | 3.783 |

## Preliminary triage

Prioritize these titles for the next, more careful dataset review:

1. Big Buck Bunny — highest mean sampled frame change and a relatively high estimated cut rate.
2. Caminandes 3: Llamigos — highest estimated cuts/minute and high sampled frame change, but shortest runtime.
3. Sintel — longest runtime and substantial sampled frame change.
4. Tears of Steel — substantial runtime and moderate sampled frame change, with fewer estimated cuts.

This is only a coarse statistical shortlist. Frame differences are not optical flow or validated motion-quality scores; estimated cuts are histogram-based approximations. These statistics do not identify characters, assess character consistency, describe scenes, or establish training suitability.

## Safety and scope

No training, optimizer step, model-weight update, video generation, or extra model download occurred during this analysis. License attribution and third-party rights still require separate review before training or redistribution.
