<div align="center">

# AC310 Studio
### The software your AOC AC310 webcam deserves

**Fisheye removal · Exposure & colour · Digital zoom & framing · Looks · Profiles · A corrected camera for Zoom, Discord, Meet and OBS: in one fast, free app for Windows 10 and 11.**

<sub>For the **AOC AC310** 2K / QHD USB webcam (shows up in Windows as **“webcam AC310”**).</sub>

[![Download for Windows](https://img.shields.io/badge/Download-Windows%20.zip-2fe0b0?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/silverrrsurferrr/AOC-AC310-Studio/releases/latest)
[![Latest release](https://img.shields.io/github/v/release/silverrrsurferrr/AOC-AC310-Studio?style=for-the-badge&color=4d8dff)](https://github.com/silverrrsurferrr/AOC-AC310-Studio/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/silverrrsurferrr/AOC-AC310-Studio/total?style=for-the-badge&color=ff4dff)](https://github.com/silverrrsurferrr/AOC-AC310-Studio/releases)

![AC310 Studio: before / after fisheye correction for the AOC AC310 webcam](docs/compare.png)

</div>

---

## Get everything out of your AC310

The **AOC AC310** is a sharp 1440p webcam with a very wide lens, and that lens comes with a strong **fisheye look**: door frames bend, walls bulge and faces near the edge get stretched. AOC doesn't ship any software for it. **AC310 Studio** fixes the lens and gives you every setting the camera has, in a modern app.

Download it, unzip it and run it. There's no account, no ads and no telemetry.

- 🔭 **Removes the fisheye distortion**, live at 30 fps, with a lens model tuned on a real AC310
- 🎯 **Lens calibration:** hold a checkerboard up to the camera for 30 seconds to measure *your* exact lens
- 📹 **Corrected camera for other apps:** pick **OBS Virtual Camera** in Zoom, Discord, Google Meet, Teams (web), Slack or OBS and get the straightened picture
- ☀️ **Every hardware setting:** exposure (auto or manual shutter), gain, brightness, contrast, saturation, sharpness and white balance
- 🔍 **Digital zoom, pan, tilt and straighten**, plus mirror and upside-down mounting
- 🎨 **Looks:** warmth, tint, shadows, vibrance and corner brightening, with one-click presets
- 🗂️ **Profiles** for different rooms and lighting, switched from the app or the tray
- 📸 **Snapshots and recording** of the corrected image
- 🪶 **Near-zero background use:** the optional tray helper uses a few MB of RAM, or you can have nothing running at all

> Exposure, colour and the other hardware settings are stored **in the camera itself**, so every app uses them, even with AC310 Studio closed.

Not sure which webcam you have? See **[Is this my webcam?](#is-this-my-webcam)**

---

## Features

### Fisheye removal
![Lens correction page with a straight-line grid over the corrected picture](docs/lens.png)

The AC310's lens behaves like a fisheye lens. AC310 Studio converts it back to a normal, straight-lined picture in a single pass on your CPU (about 3–6 ms per frame).

| Control | What it does |
| --- | --- |
| **Strength** | From the raw fisheye (0%) to perfectly straight lines (100%). Defaults to 85% to keep more of the room |
| **Lens angle** | Fine-tunes the lens model. When door frames are straight, it's right |
| **Field of view** | *Fill* crops away the curved edges; *Widest* keeps every pixel the sensor captures |
| **Optical centre** | Corrects a lens that sits slightly off-centre |
| **Before / after** | Drag the split line across the live picture |
| **Line grid** | Overlay for checking that walls and door frames are truly straight |
| **Calibration** | Measures your individual lens with a checkerboard (on a phone, tablet or paper) for a laboratory-grade correction |

### Corrected camera for Zoom, Discord, Meet, Teams and OBS
![Corrected camera page: status, output resolution and setup steps](docs/corrected-camera.png)

Turn on **Corrected camera** and choose **OBS Virtual Camera** in your video app. You get the de-fisheyed, framed and colour-graded picture, exactly as it looks in the preview.

- Uses the virtual camera driver that comes with **OBS Studio**. AC310 Studio feeds it directly, so **OBS never needs to run**.
- Keeps working **after you close the window**, using about 13% of one CPU core at 720p.
- Turn it on or off from the tray icon.
- Works in Zoom, Discord, Google Meet, Microsoft Teams on the web, Slack, OBS Studio, and Chrome / Edge sites.

> Apps that only list built-in Windows cameras (the Windows Camera app, the new Teams desktop app) can't see virtual cameras. Your hardware settings still apply there.

### Camera settings (hardware)
![Image page with the AC310's hardware settings](docs/image.png)

| Setting | Range on the AC310 |
| --- | --- |
| **Exposure** | Auto, or manual from 1/8192 s to 1 s |
| **Gain** | 0–255 |
| **Brightness** | 0–10 |
| **Contrast** | 0–20 |
| **Saturation** | 0–20 |
| **Sharpness** | 0–20 |
| **White balance** | Auto, or 5 presets |

Every slider shows the factory default, and double-click resets it. The camera driver's own property sheet is one click away.

### Framing and looks
- **Digital zoom** up to 3×, with **pan** and **tilt** to re-frame without touching the camera
- **Straighten** a camera that sits crooked on the monitor (±15°)
- **Mirror** and **upside-down** mounting
- **Looks:** Natural, Warm, Cool, Punchy, Low light and Mono, or set exposure, shadows, warmth, tint, vibrance and corner brightening yourself

All of the framing is combined with the lens correction into one operation, so it costs nothing extra.

### Profiles
![Profiles: complete camera setups switched in one click](docs/profiles.png)

A profile stores everything: camera settings, lens, framing and look. It comes with **Default**, **Bright room**, **Low light** and **Streaming**. Create your own, switch them from the tray, and import or export them as files.

### Built to be light
| What | When | Cost |
| --- | --- | --- |
| The window | only while it's open | closes completely: nothing heavy stays in memory |
| Tray helper | optional | **a few MB of RAM**, Windows **efficiency mode**; re-applies your profile when the camera is plugged in or the PC wakes |
| Corrected camera | only while it's on and the window is closed | about 13% of one CPU core at 720p |
| Nothing | Settings → Background → *Nothing* | **0 MB**: your settings are applied at sign-in, then it exits |

---

## Download and install

1. Go to **[Releases](https://github.com/silverrrsurferrr/AOC-AC310-Studio/releases/latest)** and download **`AC310-Studio-Windows.zip`**.
2. Unzip it anywhere you like (for example `Documents\AC310 Studio`) and run **`AC310 Studio.exe`**.
3. Plug in the AC310. Every change applies immediately; there's no Apply button.

**Requirements:** Windows 10 or 11 (64-bit) and an AOC AC310 webcam. For the corrected camera in other apps, install **[OBS Studio](https://obsproject.com)** once (free); it never has to be open. The WebView2 runtime is built into Windows 11 and most Windows 10 PCs.

> **"Windows protected your PC"?** The exe isn't code-signed yet, so SmartScreen may warn you the first time. Click **More info → Run anyway**. The full source code is in this repository if you'd rather check it or build it yourself.

---

## Is this my webcam?

You have an AOC AC310 if:

- It's an **AOC** webcam with the model **AC310** on the box or label
- Windows lists it in **Device Manager → Cameras** as **“webcam AC310”**
- Its hardware ID is **`USB\VID_5843&PID_E819`** (Device Manager → the camera → Properties → Details → Hardware Ids)
- It records at up to **2560 × 1440 (2K / QHD) at 30 fps**, with a built-in microphone

If your camera has a different name, AC310 Studio still opens it (it picks the first camera it finds), but the lens profile is tuned for the AC310.

---

## FAQ

**Is there software or a driver for the AOC AC310 webcam?**
Windows' own USB video driver runs the camera, and AOC doesn't publish an app for it. AC310 Studio is the app: it adds fisheye correction, every hardware setting, profiles and a corrected camera for other apps.

**How do I fix the fisheye / wide-angle distortion on the AOC AC310?**
Open AC310 Studio: correction is on by default. Fine-tune it on **Lens correction**. To get the corrected picture in Zoom, Discord, Meet or Teams, turn on **Corrected camera** and pick **OBS Virtual Camera** in that app.

**Does the AOC AC310 record in 4K?**
It offers a 3840 × 2160 mode, but in our measurements it has the same real detail as 1080p (it's upscaled inside the camera) and runs at 20 fps. **2560 × 1440 at 30 fps is its real maximum**, and that's what AC310 Studio uses by default.

**How do I change exposure, brightness or white balance on the AC310?**
On the **Image** page. Turn **Auto** off to set exposure or white balance by hand. The settings are stored in the camera, so every app uses them.

**My AC310 picture is too dark / too bright in Zoom or Teams.**
Set exposure and brightness on the **Image** page, or pick the **Low light** profile. Those settings carry over to every app.

**Can I zoom in or crop the AC310's wide view?**
Yes. Use **Framing** for digital zoom with pan and tilt, or set **Field of view** to *Fill* on **Lens correction**. Use the **Corrected camera** to get the result in other apps.

**Why can't I see the preview? It says "Another app is using the camera".**
Windows normally lets only one app read the camera at a time. Close the other app, or turn on **Corrected camera** and pick **OBS Virtual Camera** in that app; then both work at once.

**Do I need OBS Studio?**
Only for the corrected camera in other apps, because AC310 Studio uses the virtual camera driver that OBS installs. OBS itself never needs to be open. Hardware settings, the preview, snapshots and recording work without it.

**Does it need to stay running?**
No. Hardware settings live in the camera. The tray helper only re-applies them after the camera is unplugged or the PC wakes, and you can switch it off (Settings → Background → *Nothing*). The corrected camera needs a small background process only while it's on.

**Does it work with other webcams?**
It opens the AC310 first and otherwise falls back to the first camera Windows lists. Hardware settings work with most USB webcams, but the default lens profile is tuned for the AC310. Use **Calibration** for a different lens.

---

## Build from source

```powershell
git clone https://github.com/silverrrsurferrr/AOC-AC310-Studio.git
cd AOC-AC310-Studio
pip install -r requirements.txt
python app.py            # open the app
python app.py --tray     # start in the tray only
```

Build the app:

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --windowed --name "AC310 Studio" --icon ui/icon.ico --add-data "ui;ui" --hidden-import comtypes.stream --exclude-module tkinter app.py
```

<details>
<summary>Project layout</summary>

| File | Purpose |
| --- | --- |
| `app.py` | Entry point and process modes (`--ui`, `--tray`, `--startup`, `--apply`, `--vcam`); the window's API |
| `uvc.py` | Hardware controls through DirectShow (IAMVideoProcAmp / IAMCameraControl) |
| `lens.py` | Fisheye model, remap tables, looks and checkerboard calibration |
| `engine.py` | Capture, processing pipeline, live preview stream, snapshots, recording |
| `vcam.py` | Feeds the OBS Virtual Camera driver (shared-memory NV12 queue) |
| `service.py` | Tray helper (pure ctypes: no web engine, no OpenCV) |
| `config.py` | Settings and profiles (`%APPDATA%\AC310 Studio\config.json`) |
| `winframe.py` | Window resizing and snapping |
| `ui/` | Interface (HTML / CSS / JS) |

</details>

---

<sub>AC310 Studio is an independent, unofficial project and is not affiliated with or endorsed by AOC or TPV Technology. “AOC” and “AC310” are used only to identify compatible hardware. OBS Studio is a trademark of its respective owners. The screenshots use a test pattern in place of a camera feed.</sub>

<sub>Keywords: AOC AC310 software, AOC AC310 driver, AOC AC310 webcam app, AOC AC310 fisheye fix, AOC AC310 settings, AOC webcam software, AOC 2K webcam software, AOC QHD webcam, webcam AC310, AC310 webcam driver Windows 11, webcam fisheye correction Windows, remove webcam fisheye distortion, wide angle webcam distortion fix, webcam lens correction, webcam barrel distortion, webcam exposure settings Windows, webcam white balance control, webcam digital zoom software, webcam virtual camera fisheye, OBS virtual camera without OBS, Zoom webcam fisheye fix, Teams webcam distortion fix, Discord webcam settings.</sub>
