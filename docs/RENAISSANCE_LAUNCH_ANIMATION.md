# Stellar Genesis (launch sequence)

The birth of the sun, told in full. It replaced the earlier 7.5 s shader sequence in 2.7.0; the owner chose it
from three concepts (`docs/redesign/prototypes/prometheus-boot.html`, proposal §9).

Code:
* `app/services/launch_sequence.py`: timeline, versions, skip, fades and start-up checks. It is pure Python,
  unit-tested in `tests/test_renaissance.py`.
* `app/ui/launch.py`: the QPainter scene and the overlay.
* `app/ui/launch_sun.py`: the newborn sun, a faithful port of the mockup's `drawSun`. Parts:
  * glow, corona flames, streamers and prominences;
  * the photosphere: granulation, sunspots, filament, highlight and limb darkening;
  * the rim, plus a shock arc and flare while the sun is newborn.
  It uses the mockup's own seeded layout.
* `app/ui/sun.py` `paint_solar`: the Home sun. The launch sun changes into it during the flight, so the landing is
  seamless.

Real-window screenshots `docs/screenshots/renaissance/00a`–`00g` come from `tools/renaissance_screens.py`.

| Concept time | What is drawn |
|---|---|
| 0.0–1.4 s | **The spark:** an ember of stolen fire streaks across the dark to the centre. |
| 1.3–4.9 s | **Nebula collapse:** 1,600 particles in a two-armed spiral fall inward and speed up. |
| 3.6–6.0 s | **Protostar:** an accretion disk and blue-white polar jets; the core beats. |
| 6.0 s | **Ignition:** a white flash, a chromatic shockwave and debris streaks. |
| 6.0–7.9 s | **A sun is born:** it grows, wild at first, then settles; three orbits are drawn in, passing behind it. |
| 8.0–10.3 s | **Identity:** PROMETHEUS forms from embers thrown off the sun, then the tagline. |
| 9.6–12.0 s | **Dedication:** "Created with love." appears in the cinematic version only. |
| 12.0–13.4 s | **Hand-off:** the sun flies to the Home sun and changes into its exact look while the scene fades away. |

**Versions** (`choose_mode`):
* **Cinematic (13.4 s):**
  * on the first launch, and once after a feature update (the major.minor version changes; patches do not count);
  * from Settings → Appearance → Replay the introduction.
  * Once it has started it counts as seen, even if skipped.
* **Everyday (2.6 s):** on other starts. It is the same story with its key moments played back to back (`SHORT_SEGMENTS`).
* **Reduce motion:**
  * a still frame of the newborn sun with its orbits and name, then a 0.9 s fade;
  * 4.4 s on a first launch (with the dedication), 1.6 s otherwise.
* **Off:** Settings → Appearance (`launch_animation`).

**Start-up checks:** the lines at the bottom left are real state, read from what is already loaded. Nothing is
contacted for the sequence.

| Line | Source | Results |
|---|---|---|
| State · data folder | the data folder exists and is writable | OK / ✕ NOT WRITABLE |
| Memory · N facts | `memory_graph.stats()` | OK |
| Engineering lab · N experiments | experiment files counted by name | OK |
| Safety gate | the auto-approve setting | ARMED / ! OPEN |
| Model · provider | whether a provider is configured | CONFIGURED / ✕ NOT SET UP |

The model line never says "reachable", because nothing was asked.

**Behaviour:**
* **It never blocks start-up.** The window is built first and the overlay sits on top. A safety timer reveals the
  app 4 s after the planned end whatever happens, and an exception skips the sequence.
* **Skip:** click, Esc, Enter or Space jumps to the hand-off; a second press closes it at once.
* **Landing:** the sun lands on the Home sun when Home is the section shown at start. Otherwise it fades in place.
* **Once per application start.** It does not play when restoring from the tray or on navigation.
* **First run:** onboarding opens after the sequence.

**Performance** (measured in this repository's Linux container under Xvfb, software rendering, real window
1360×860):
* cinematic: median frame 17.1 ms, 95th percentile 31.8 ms;
* everyday: median 24.0 ms, 95th percentile 41.2 ms.
* The sun costs about 11 ms of each frame on its own.
* Two measures keep it fast:
  * its wide glow is a cached image;
  * its faint streamers are stroked without antialiasing.
* The ember wordmark and the sun's granulation texture are prepared when the sequence starts, so the first frame
  that needs them does not stall.
* While the scene covers the window, the window underneath is not repainted.
* Not yet measured on a real Windows PC.
