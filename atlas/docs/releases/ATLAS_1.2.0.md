## ATLAS 1.2 — the Spatial AI Workshop

### New in 1.2
- **Spatial AI Workshop** (rail → Projects → Spatial Workshop). Your real project records and workspace files
  appear as cards around ATLAS's neural core:
  - goals, requirements, milestones and decisions;
  - tasks, specialist missions and ORBIT sessions;
  - workspace files.

  You can drag, zoom, fit, arrange and group cards, and put a card aside (undoable). Each canvas keeps its
  layout. **Moving a card never moves or changes the file.**

  Previews are read-only: text, PDF and DOCX text, images, and STL, OBJ and GLB models in 3D (rotate, zoom,
  reset).
- **A visualiser that only shows what is really happening.** It has 13 states (listening, thinking, using a tool,
  waiting for approval, speaking and others), each driven by a real event. The decorative motion is grey and
  labelled as decoration. Approvals are still decided only in the usual approval card; the Workshop shows them
  and points to that card.
- **Floating orb** (off by default; Settings → Workshop & orb, or the Orb button). A small always-on-top window
  showing ATLAS's state and, while ATLAS speaks or listens, the real audio level. Click it to open ATLAS, drag
  it anywhere, or click × to hide it.
- **Experimental webcam hand tracking** (off by default).
  - Turn it on in Settings, then press *Start camera*. ATLAS asks first, shows CAMERA ON while the camera runs,
    and stops it when you press Stop, leave the page or minimise.
  - Video is processed on your computer by Google's MediaPipe Hand Landmarker and is never recorded or sent.
  - The model (7.8 MB) is downloaded only when you ask, and is checked against a pinned fingerprint.
  - Gestures move, scale, rotate and put aside cards. **A gesture can never approve, send, delete or run
    anything.**
- **Restart recovery that never guesses.**
  - If ATLAS closes while a step is running, the step is now *uncertain*, not *cancelled*.
  - In Mission Control, *Check what happened* compares the workspace with the exact approved action. This
    covers new files and drafts; for other tools the result is "unknown".
  - You then record what happened. Writes, sends and publications are never re-run.
- **No silent step-up to a costlier model tier.** When the tier you chose is unavailable and a higher one is
  used, the conversation says so: which tiers, which model and provider, and why. Settings → Model routing →
  *Never step up automatically* refuses instead of stepping up.

### Fixed
- Linux: on short windows the navigation rail's scrollbar could swallow clicks on the rail icons.
- The 8 ORBIT lint warnings.

### Verified for this release
- Automated tests: Rust 275 passed (7 ignored); frontend 156.
- End-to-end on Linux and Windows, 28 of 28 plus the restart phase. This includes:
  - the Workshop with a real project and files;
  - a real approval shown as WAITING FOR APPROVAL, with no way to approve it from the Workshop or the orb;
  - the orb window opening and closing on both systems;
  - no camera request before consent.
- Hand tracking was checked with the real model on a still test photo through a simulated camera, not with a live
  webcam.
- The release workflow's install, upgrade (from 1.1.0, with the schema 11 → 12 backup) and uninstall gates.

### Not verified yet
- Hand tracking with a live webcam inside the desktop app.
- The orb's transparency and dragging as seen by a person on Windows.
- Anything on macOS beyond the build.
