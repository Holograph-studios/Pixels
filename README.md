# Pixels

A customizable pixel-art AI desktop companion for **Windows, macOS, and Linux** by **Holograph Studios**.

- **Website:** https://holograph-studios.github.io/Pixels/
- **Downloads:** https://github.com/Holograph-studios/Pixels/releases
- **License:** MIT

## Features

- **Desktop companion:** Transparent, borderless, draggable, always-on-top sprite with speech bubbles, idle walking, auto-sleep, scroll-to-resize, and system tray menu.
- **5 starter characters + Character Creator:** `Tiny Robot`, `Digital Spirit`, `Pixel Cat`, `Mini Astronaut`, and `Glowing Pixel Orb`, each with 6 animated states (`idle`, `walking`, `talking`, `thinking`, `listening`, `sleeping`). Recolor, tweak speed/size, save presets, and import custom PNG sprite sheets without restarting.
- **Custom identity & wake word:** Rename the assistant (e.g., `Nova`, `Orion`, `Pixie`) and Pixels offers to update its wake word automatically (`"Hey Nova"`).
- **Voice pipeline:** Continuous wake-word detection, push-to-talk, mute toggle, automatic skipping of silent virtual microphones, Faster-Whisper (local) or SpeechRecognition STT, and interruptible Edge TTS with native offline fallbacks (Windows SAPI5, macOS `say`, Linux `espeak-ng`).
- **AI providers:** Local **Ollama**, **Google Gemini API** (defaults to low-quota `gemini-3.5-flash-lite` with live model filtering), and **OpenAI-compatible APIs**.
- **Safe computer automation:** Allowlisted tool calling for apps, windows, files (Recycle Bin/Trash delete), mouse/keyboard/shortcuts, screenshots, CPU/RAM/disk/battery info, volume control, OS settings, and screen lock.

## Platform Support

| OS | App/Window Control | Volume | Offline TTS | Secrets | Login Startup |
| --- | --- | --- | --- | --- | --- |
| Windows 10/11 | Start Menu + Win32 | `pycaw` | SAPI5 | Keyring / DPAPI | `HKCU\...\Run` |
| macOS | `/Applications` + AppleScript | `osascript` | `say` | Keyring / Keychain CLI | `~/Library/LaunchAgents` |
| Linux | `.desktop` + `wmctrl`/`xdotool` | `wpctl`/`pactl`/`amixer` | `espeak-ng` | Keyring / `secret-tool` | `~/.config/autostart` |

## Run from Source

```bash
git clone https://github.com/Holograph-studios/Pixels.git
cd Pixels
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Or use the portable launch scripts (auto-detect `.venv` or system Python):
- **Windows:** `scripts\launch.bat`
- **macOS / Linux:** `./scripts/launch.sh`

Optional local Whisper STT:
```bash
pip install faster-whisper
```

Optional Linux system utilities:
```bash
sudo apt install portaudio19-dev libxcb-cursor0 wmctrl espeak-ng libsecret-tools
```

## Build Binaries

Run on the target OS:
```bash
python build_exe.py
```

GitHub Actions (`.github/workflows/release.yml`) automatically runs tests and builds Windows, macOS, and Linux archives on every push to `main` and publishes GitHub Releases when a `v*` tag is pushed.

## Security

- Strict 23-tool allowlist and argument schema validator — no arbitrary LLM shell execution.
- Explicit confirmation dialog required for destructive/sensitive actions (`delete_file`, `close_app`, `lock_computer`, and by default `mouse_control`, `keyboard_control`, `capture_screenshot`).
- OS system directories are protected against modification/deletion.
- API keys are never written to `config.json` or logs.
- File previews returned to the LLM are wrapped in `<untrusted_content>` tags.
- Emergency Stop button (`Ctrl+Shift+Esc`) halts automation and speech immediately.

## Tests

```bash
pytest -v
```
