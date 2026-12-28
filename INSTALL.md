> **Looking for Prometheus Desktop instead?** It is a different application (the solar orb).
> See [docs/desktop-evolution/WINDOWS_INSTALLATION.md](docs/desktop-evolution/WINDOWS_INSTALLATION.md).
> Everything below is about ATLAS Co-Pilot.

# How to install ATLAS Co-Pilot (Windows)

ATLAS Co-Pilot is a desktop AI companion. This page gets it running on a Windows PC in about 10 minutes.

**You need:** Windows 10 or 11 (64-bit), an internet connection, and one AI service: an API key from Anthropic,
OpenAI, OpenRouter, Mistral or Cerebras, or the free Ollama app if you'd rather run AI on your own PC (see step 4).

---

## 1. Download

**[⬇ Download ATLAS-Co-Pilot-Setup-x64.exe](https://github.com/Nacrozma/Prometheus/releases/download/atlas-v1.2.0/ATLAS-Co-Pilot-Setup-x64.exe)** (version 1.2.0)

All files for this version are on the [release page](https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.2.0):

| File | What it is |
|---|---|
| `ATLAS-Co-Pilot-Setup-x64.exe` | **The installer. Use this one.** |
| `ATLAS-Co-Pilot-x64.msi` | The same app as an MSI package, for IT-managed PCs. Most people don't need it. |
| `SHA256SUMS.txt` | Checksums, to confirm the download isn't damaged (optional, see the end of this page). |

**Already have an earlier version?** Run the new installer over it. Your conversations, settings, memories and
keys are kept. Voice (step 6) arrived in 0.4.0. New in 0.4.2: a guided voice setup, and the tray icon, global shortcut and notifications (step 7). New in 0.5.0: ORBIT, Tasks and reminders. New in 0.7.0: the ORBIT universe. New in 1.0.0: project workspaces (an upgrade keeps everything and writes a backup of the old database first; see atlas/docs/ATLAS_1_0_MIGRATION.md). New in 1.1.0: the Neural Genesis introduction and a short everyday start-up (an upgrade from 1.0.0 changes nothing in your data). New in 1.2.0: the Spatial AI Workshop, an optional floating orb and experimental hand tracking (off by default); an upgrade adds one database column and keeps a backup of the old database. If you use the Prometheus link and are
coming from 0.2.0, also update `sibling_adapter.py` on the Prometheus side (it has a security fix).

## 2. Install

1. Open your **Downloads** folder and double-click **`ATLAS-Co-Pilot-Setup-x64.exe`**.
2. Windows will probably show a blue box saying **"Windows protected your PC"**. The app isn't code-signed
   yet, which costs money, so Windows doesn't recognise the publisher. Click **More info**, then **Run anyway**.
3. Follow the installer (Next → Install → Finish). It installs only for your Windows account, so it won't ask for
   an administrator password.
4. If your PC is missing Microsoft's WebView2 component (rare on Windows 10/11), the installer downloads it
   automatically.

ATLAS Co-Pilot is now in the **Start menu**, with a shortcut on the desktop.

## 3. First launch

Open **ATLAS Co-Pilot**. A brief introduction plays the first time (about 14 seconds; press **Esc** to skip,
and replay it any time from Settings → About). Then a short setup walks you through:

1. **Welcome:** click *Get started*.
2. **About you:** what Atlas should call you and its personality: Professional, Friendly, Analytical, Concise,
   Detailed or Creative (all optional, and changeable later in Settings → Companion).
3. **Your data:** where things are stored. Just read and continue.
4. **AI model:** connect the AI service (step 4 below).
5. **Workspace:** click **Use Documents/Atlas Workspace**. This is the only folder Atlas may create files in.
   You can add a small sample file to try things with.
6. **The Atlas:** a quick look at the map of what Atlas can do.
7. **Forge & siblings:** what Atlas Forge (engineering) is, how costs work, and the optional Prometheus link.
8. **Ready:** click **Start your first conversation**.

## 4. Connect an AI service (pick one)

Atlas needs an AI model to think with. Pick **one** of these:

### Option A: Anthropic (Claude). Recommended.
1. Go to **[console.anthropic.com](https://console.anthropic.com)** and create an account.
2. Open **Billing** and add a small amount of credit (for example $5). Usage is pay-as-you-go.
3. Open **API Keys**, click **Create Key**, and copy it (it starts with `sk-ant-`).
4. In Atlas, at the **AI model** step (or later under **Integrations → Add provider**), choose
   **Anthropic (Claude)**, paste the key, and click **Save and test connection**.
5. You should see **Connected**. The default model is `claude-opus-5-5`; you can switch to a cheaper model
   in the provider card's **Default model** menu.

### Option B: OpenAI
1. Go to **[platform.openai.com](https://platform.openai.com)**, add billing credit, then open **API keys** and
   create a key.
2. In Atlas choose **OpenAI**, paste the key, click **Save and test connection**, then pick a model from the list.

### Option C: OpenRouter, Mistral or Cerebras
Create a key on that service's website (openrouter.ai → Keys, console.mistral.ai → API Keys, or
cloud.cerebras.ai → API Keys). In Atlas choose the service, paste the key into the field marked
"Paste your … API key", click **Save and test connection**, then pick a model.

### Option D: Ollama. Free, and runs entirely on your PC.
1. Download and install Ollama from **[ollama.com](https://ollama.com)**.
2. Open **Command Prompt** and run: `ollama pull qwen3`. This downloads a model, several GB.
3. In Atlas choose **Ollama (on this computer)**, type `qwen3` as the model, and click **Save and test connection**.

   Local models need a reasonably powerful PC (16 GB of RAM or more recommended) and are slower than cloud models.

**About your key:** Atlas stores it in Windows Credential Manager, never in plain text, and never shows it again.
Only the AI service you chose receives your messages.

## 5. Try it

- Ask anything, e.g. *"Help me plan a relaxing weekend."*
- Ask it to *"draft a short note thanking a friend and save it."* Atlas will ask your **approval** before it
  creates the file. Click **Approve** and the file appears in `Documents\Atlas Workspace\Drafts`.
- Open **Atlas Map** (the orbit icon on the left) to see everything Atlas can use.
- Press **Ctrl + K** at any time to search for any command.
- **Atlas Forge** (hammer icon, Ctrl + 4): pick a code project folder and work on it with Atlas. Every edit,
  command and commit waits for your approval and can be reverted. Guide:
  [atlas/docs/FORGE.md](atlas/docs/FORGE.md).
- **Costs:** Settings → Usage & budgets shows estimated spend and lets you set per-request, daily, monthly and
  per-mission limits. Settings → Model routing picks cheaper or stronger models automatically.
- **Prometheus (optional):** if Prometheus is on the same PC, open **Siblings** to pair them. Guide:
  [atlas/docs/PAIRING.md](atlas/docs/PAIRING.md).

## 6. Voice (optional)

Atlas can listen and speak entirely on your PC: no speech service, no API key, and it works offline once
set up. Voice is off until you turn it on.

**Easiest:** Settings → Voice → **Guided setup…** walks you through the downloads, choosing your
speakers and microphone, and a test of each. The manual steps are:

1. **Turn it on:** Settings → Voice → turn on **Voice**.
2. **Download speech output:** click **Set up speech output**. That is the engine (about 24 MB) and the
   Alba voice (about 67 MB); other voices are optional.
3. **Download speech recognition:** click **Set up speech recognition**. That is the engine (about 4 MB)
   and the Whisper base model (about 148 MB). Settings → Voice recommends a model for your PC, and
   **Run benchmark** measures the real speed.
4. **Talk:** in the Companion, click the microphone (or press **Ctrl + Shift + Space**), speak, then click
   again. Your words appear in the message box to check before sending.
   * Windows asks once for microphone access.
   * If it's blocked: Settings → Privacy & security → Microphone → allow desktop apps.
5. **Hear replies:** turn on **Read replies aloud** (or the speaker button above the message box).
   **Esc** stops speech.

6. **Check it on your PC:** Settings → Voice → **Voice check** tests your real speakers and microphone
   and shows what Atlas measured. Voice has only been tested on machines without audio devices so far,
   so this check is the first real test. Checklist:
   [atlas/docs/VOICE_HARDWARE_VALIDATION.md](atlas/docs/VOICE_HARDWARE_VALIDATION.md).

Every download is checked against its publisher's checksum. To free the space, use **Remove** in
Settings → Voice. Troubleshooting: [atlas/docs/VOICE_TROUBLESHOOTING.md](atlas/docs/VOICE_TROUBLESHOOTING.md).

## 7. Tray, global shortcut and notifications (optional)

Settings → **Desktop**. Nothing here is needed to use Atlas, and all of it can be turned off.

| Option | What it does | Starts |
|---|---|---|
| Tray icon | Atlas icon near the clock: Open, Talk, Quit | On |
| Keep running when the window is closed | Closing hides Atlas in the tray; quit from the tray menu | Off |
| Global shortcut | Brings Atlas forward from any app, ready to type. Default **Ctrl + Alt + Space**; click **Change…** and press the keys you want | Off |
| System notifications | Windows notifications for approvals, finished replies, missions and failures. Choose which kinds, and whether to show what they're about | Off |

Atlas's own notification list (the bell at the bottom left) always works, whatever these are set to.

**Not yet checked by a person.** These have been tested by automated runs only, so please try them once:

1. Turn on **Global shortcut**. It should say **Active**. Switch to another app and press it: Atlas
   comes forward with the caret in the message box. If it says the shortcut is used by another app,
   choose a different one.
2. Turn on **System notifications**, click **Send a test notification**. A Windows notification should
   appear. If not: Windows Settings → System → Notifications → allow **ATLAS Co-Pilot**.
3. Click the tray icon: Atlas opens. Right-click: Open, Talk, Quit.
4. Turn on **Keep running…**, close the window, and bring Atlas back from the tray or the shortcut.

Details and the limits on Linux and macOS: [atlas/docs/ATLAS_DESKTOP_PRESENCE.md](atlas/docs/ATLAS_DESKTOP_PRESENCE.md).

---

## Uninstalling

1. *(Optional, to remove your saved key)* In Atlas: **Settings → Data & privacy → Remove all keys**.
2. Windows **Settings → Apps → Installed apps → ATLAS Co-Pilot → Uninstall**.
3. *(Optional, to delete your conversations and memories)* Press **Win + R**, type
   `%APPDATA%\app.atlascopilot.desktop`, press Enter, and delete that folder.

Files Atlas created in `Documents\Atlas Workspace` are yours and are left in place.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Windows protected your PC" | Click **More info → Run anyway** (see step 2). |
| The provider says **Authentication failed** | The key was mistyped or revoked. Go to **Integrations**, click **Replace key**, paste a fresh key, then **Test connection**. |
| **Rate limited** or **No credit** errors | Add credit / wait a minute on the provider's website. |
| Ollama: "couldn't reach the provider" | Make sure Ollama is running (its icon is in the system tray) and that you pulled a model. |
| Something looks wrong | **Settings → Diagnostics → Copy** gives a report with no messages or keys in it. Send it to whoever set this up for you. |

## Checking the download (optional)

In PowerShell, in your Downloads folder:

```powershell
Get-FileHash .\ATLAS-Co-Pilot-Setup-x64.exe -Algorithm SHA256
```

For version 1.2.0 it must be `13e39fe5166c72ee97ffce37b017b9e5a7859ac652eae684820ef8cece25d361`.

(The same values are in `SHA256SUMS.txt` on the release page.)

---

*Other systems:* Windows is the supported platform for this release. To build ATLAS Co-Pilot on macOS or Linux,
see [atlas/docs/SETUP.md](atlas/docs/SETUP.md). More detail on Windows (data locations, code signing) is in
[atlas/docs/WINDOWS.md](atlas/docs/WINDOWS.md).
