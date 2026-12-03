# Prometheus Desktop 2.7.0 — Stellar Genesis

Published on the owner's instruction after every Windows check passed. Unsigned installer. Earlier releases stay
published unchanged.

Prometheus now opens with **Stellar Genesis**, the start-up sequence the owner chose from three concepts: the birth of
its sun, told in full. Details: `docs/RENAISSANCE_LAUNCH_ANIMATION.md`.

## What is new

* **The story (13.4 s, cinematic version):**
  1. an ember of stolen fire streaks to the centre;
  2. a spiral nebula collapses;
  3. a protostar with polar jets ignites in a white flash and a chromatic shockwave;
  4. a sun is born with its three orbits;
  5. PROMETHEUS forms from embers, followed by "Created with love.";
  6. the sun flies to the Home sun and becomes it while the scene fades.
* **The newborn sun matches the approved mockup:** it is a faithful port of the mockup's sun (`app/ui/launch_sun.py`),
  with the mockup's own seeded layout:
  * corona flames, streamers and prominence loops;
  * a granulated photosphere with sunspots, a filament and limb darkening;
  * a shock arc and flare while it is new.
* **Three versions:**
  * cinematic: on the first launch, once after each feature update, and from Settings → Appearance → Replay the
    introduction;
  * everyday (2.6 s): on other starts;
  * reduced motion: a still frame, then a short fade.
  * Settings → Appearance can turn it off.
* **Start-up checks are real:** the lines at the bottom left (data folder, memory, engineering lab, safety gate, model)
  are read from state that is already loaded. Nothing is contacted. The model line never claims a provider is reachable.
* **It never blocks start-up:**
  * the window is built first, and a safety timer reveals the app whatever happens;
  * click, Esc, Enter or Space skips to the hand-off, and a second press closes it.
* It is drawn with QPainter (no OpenGL needed). Frame times under Xvfb software rendering are a median of 17.1 ms
  (95th percentile 31.8 ms). The glow is cached, and faint streamers skip antialiasing.

## Verified

* Linux: `python -m pytest tests -q`: 640 passed, 2 skipped. The window smoke test drives the cinematic, skip and
  everyday paths; real-window screenshots are in `docs/screenshots/renaissance/00a`–`00g`.
* Windows (GitHub VMs), in the release run, before publishing:
  * the test suite and the packaged app's self-test;
  * install, upgrade over an older build (data kept) and uninstall (data kept).
  * The same checks also passed on the sun commit `fe4e32d`
    ([run 47152048423](https://github.com/Nacrozma/Prometheus/actions/runs/47152048423)).

## Not verified

* Not yet watched on a physical Windows PC. The owner asked for the release before that review, so timing, feel and
  GPU behaviour on real hardware are untested.
* Code signing: the installer is still unsigned.
