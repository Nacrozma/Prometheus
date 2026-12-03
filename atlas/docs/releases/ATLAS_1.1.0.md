## ATLAS 1.1 — Neural Genesis

Atlas now introduces itself with **Neural Genesis**, the start-up sequence the owner chose from three concepts, and
opens with a short version of it every day. Details: `docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`.

### New in 1.1
- **Neural Genesis introduction (16.4 s).** The sequence:
  1. a single neuron fires;
  2. synapses branch out to every edge of the window;
  3. every branch tip is pulled back to become a point of Atlas's neural core;
  4. the core comes online with rings, a shockwave and a hex wave;
  5. the chevron draws itself in and ATLAS decodes letter by letter;
  6. **"Created with love."**, then "Welcome. I'm Atlas. It's good to finally meet you."

  The two lines are never on screen together: the first fades out before the second fades in. Atlas speaks the
  welcome when a voice is installed, and its voice ring moves only with that real sound.
- **Everyday start-up (2.7 s).** Every later start shows the same story compressed, without words. It is on by default
  and can be turned off in **Settings → Desktop → Start-up animation**. It never plays with reduced motion or when
  Atlas starts hidden in the tray, and click or Esc skips it.
- **Reduced motion:** a still frame of the finished core while the words keep their reading time.
- The full introduction still plays once (on a first install) and can be replayed from Settings → About.

### Fixed
- **Stopping a Forge command on Linux could kill every process of the user.** Atlas stopped a timed-out or cancelled
  command with `kill -KILL -<group>`. The `kill` in procps-ng 4.0.4 (Ubuntu 24.04) misreads that and keeps only the
  first digit of the group id, so a group id starting with 1 became "kill all my processes". Atlas now signals the
  command's own process group directly (`killpg`). Windows (`taskkill`) and macOS were not affected. This was also
  why the Ubuntu CI build had been failing since November.
- The navigation rail fits the default 860 px window without scrolling (the 1.0 section groups made it taller).

### Installation and upgrade
- Upgrading from 1.0.0 keeps everything; there is no database change. Settings files from 1.0.0 gain the new
  `startup_animation` setting, switched on.
- If the introduction was already seen (or skipped) in an earlier version, an upgrade opens with the everyday start-up;
  otherwise the full introduction plays once.

### What was tested, and how
- **Software tests:**
  * Typecheck and lint.
  * 127 frontend unit tests.
  * All Rust tests on Windows, macOS and Ubuntu CI; locally, atlas-core passed 257, with 7 skipped because they
    need live keys, a running Prometheus or the real voice engines.
  * The desktop end-to-end suite (27 tests) on Windows and Ubuntu. Ubuntu needed one re-run for an intermittent
    timeout in the specialists test.
  * Model providers are simulated (scripted, no live calls).
- **Animation:** measured at a median frame time of 16.7 ms (60 fps) in headless Chromium. The dedication and
  welcome were checked never to overlap, and the replay and everyday versions end by themselves.
- **Release gates:** the installer below passed the install, upgrade-from-1.0.0 and uninstall gates on a
  GitHub-hosted Windows runner before it was published.
- **Not tested:** watching the introduction on a physical Windows PC (timing, feel, text at that DPI); paid AI
  providers.

### Known limitations
- The installer is not code-signed, so Windows SmartScreen will warn.
- The introduction's core settles in place; Home has no hero core for it to fly into yet.
- macOS and Linux builds are not published.
