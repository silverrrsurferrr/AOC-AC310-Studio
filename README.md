<div align="center">

# AC310 Studio
### The software your AOC AC310 webcam deserves

**Fisheye removal · Its own virtual camera · AI background blur & replacement · Face tracking · AR masks · 27 looks · 23 effects · Name tags & overlays: in one fast, free app for Windows.**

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
- 📹 **AC310 Studio Camera, its own virtual camera:** pick it in Zoom, Microsoft Teams (including the new desktop app), Discord, Google Meet, Slack, OBS or the Windows Camera app. **No OBS needed**
- 🪄 **AI background:** blur it, replace it with a picture or a looping video, or key out a real green screen
- 🙂 **Auto framing** that follows your face like a camera operator, plus **27 AR masks**, including 6 full-face masks, and **your own masks** from any PNG
- 🎨 **27 looks** (Cinematic, Teal & orange, Golden hour, Noir…) previewed on your own picture, with pro grading controls
- ✨ **23 live effects:** cartoon, comic book, sketch, watercolour, VHS, glitch, thermal, night vision, kaleidoscope and more
- 🏷️ **Overlays:** name tag, clock, logo, frames and a **Be right back** button that pauses your camera in every app at once
- ☀️ **Every hardware setting:** exposure, gain, brightness, contrast, saturation, sharpness and white balance
- 🔍 **Digital zoom, pan, tilt and straighten**, plus mirror and upside-down mounting
- 🗂️ **Profiles** for different rooms and lighting, switched from the app or the tray
- 🔄 **Updates itself** from this page's releases, checked against GitHub's checksum
- 🪶 **Near-zero background use:** the tray helper uses about 4 MB of RAM, or you can have nothing running at all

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

### AC310 Studio Camera: your picture in every app
![Corrected camera page: AC310 Studio Camera installed and ready](docs/corrected-camera.png)

Install **AC310 Studio Camera** once from the Corrected camera page (Windows asks for permission one time), turn on **Corrected camera**, and pick **AC310 Studio Camera** in your video app. You get everything you set up here: the fisheye fix, framing, look, effect, background, mask and overlays.

- A real Windows 11 camera, so it shows up **everywhere**: Zoom, Microsoft Teams (new and classic), Discord, Google Meet, Slack, OBS, Chrome / Edge sites and the **Windows Camera app**.
- **Starts by itself** when an app opens it, even with the window closed, and stops again afterwards. Nothing runs while no app is using it.
- Sends up to 1920 × 1080 at 30 fps, at whatever size the app asks for.
- **OBS Studio is optional.** If you use OBS anyway, AC310 Studio can also feed OBS Virtual Camera (and does so automatically on Windows 10).

### AI background, face tracking and masks
![Face & masks page with the mask gallery](docs/masks.png)

| Feature | What it does |
| --- | --- |
| **Background** | Blur, image, looping video, solid colour, dim, colour pop or pixelate, behind you |
| **AI cut-out** | No green screen needed. Runs on your graphics card through DirectML (about 10 ms a frame), or on the CPU |
| **Green screen** | Chroma key for a real green or blue screen, with similarity, smoothness and spill removal |
| **Your own backgrounds** | Add any picture (JPG, PNG, WebP) or video (MP4, MOV, WebM) |
| **Auto framing** | Close-up, head, upper body or wide; follows you smoothly and fits groups |
| **Masks** | 27 built-in: glasses, hats, crowns, ears, mustaches, and full-face Porcelain, Frog, Robot, Sugar skull, Fox and Alien |
| **Your own masks** | Any PNG (a white background is removed for you), placed on the eyes, head, nose, mouth, chin or whole face, with size, offset and rotation |
| **Touch-up** | Smooth skin, a soft face light and a spotlight |
| **Privacy** | Blur or pixelate every face in the picture |

![Background page with built-in backdrops](docs/background.png)

### Looks and effects
![Looks page: 27 colour grades previewed on the live picture](docs/looks.png)

**27 looks**, from *Bright & clean* and *Low light* to *Cinematic*, *Teal & orange*, *Kodachrome*, *Noir*, *Cyberpunk* and *Infrared*, each previewed on your own picture. Fine-tune exposure, contrast, highlights, shadows, fade, warmth, tint, saturation, vibrance, split toning, sharpening, grain and vignette.

![Effects page with the comic book effect](docs/effects.png)

**23 effects** with a strength slider: cartoon, comic book, pencil and colour sketch, watercolour, halftone, ASCII, Matrix, pixel art, pop art, duotone, thermal, night vision, VHS, glitch, retro CRT, neon edges, emboss, dreamy glow, tilt-shift, mirror world, kaleidoscope and negative.

### Overlays
![Overlays page with a name tag and clock](docs/overlays.png)

- **Name tag** (lower third) in four styles, left or centred
- **Clock** with optional date
- **Your logo**, with position, size and opacity
- **Frames:** rounded, neon, film, soft and Polaroid with a caption
- **Be right back:** press <kbd>B</kbd> or the button under the preview, and every app sees a pause card with your message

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

### Framing
- **Digital zoom** up to 3×, with **pan** and **tilt** to re-frame without touching the camera
- **Straighten** a camera that sits crooked on the monitor (±15°)
- **Mirror** and **upside-down** mounting

All of the framing is combined with the lens correction into one operation, so it costs nothing extra.

### Profiles
![Profiles: complete camera setups switched in one click](docs/profiles.png)

A profile stores everything: camera settings, lens, framing, look, effect, background, face and overlays. It comes with **Default**, **Bright room**, **Low light** and **Streaming**. Create your own, switch them from the tray, and import or export them as files.

### Built to be light
| What | When | Cost |
| --- | --- | --- |
| The window | only while it's open | closes completely: nothing heavy stays in memory |
| Tray helper | optional | **about 4 MB of RAM**, Windows **efficiency mode**; re-applies your profile when the camera is plugged in or the PC wakes, and starts the corrected picture when an app opens AC310 Studio Camera |
| Corrected camera | only while an app is using it and the window is closed | about 13% of one CPU core at 720p, more with AI background or effects |
| Nothing | Settings → Background → *Nothing* | **0 MB**: your settings are applied at sign-in, then it exits |

---

## Download and install

1. Go to **[Releases](https://github.com/silverrrsurferrr/AOC-AC310-Studio/releases/latest)** and download **`AC310-Studio-Windows.zip`**.
2. Unzip it anywhere you like (for example `Documents\AC310 Studio`) and run **`AC310 Studio.exe`**.
3. Plug in the AC310. Every change applies immediately; there's no Apply button.

**Requirements:** Windows 11 (or Windows 10 64-bit) and an AOC AC310 webcam. AC310 Studio Camera needs Windows 11; on Windows 10, the corrected picture goes to OBS Virtual Camera instead (install **[OBS Studio](https://obsproject.com)** once; it never has to be open). The WebView2 runtime is built into Windows 11 and most Windows 10 PCs.

**Updating:** AC310 Studio checks this page for new versions and can install them for you (Settings → Updates → **Update now**, or turn on automatic installs).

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
Open AC310 Studio: correction is on by default. Fine-tune it on **Lens correction**. To get the corrected picture in Zoom, Discord, Meet or Teams, turn on **Corrected camera** and pick **AC310 Studio Camera** in that app.

**Does the AOC AC310 record in 4K?**
It offers a 3840 × 2160 mode, but in our measurements it has the same real detail as 1080p (it's upscaled inside the camera) and runs at 20 fps. **2560 × 1440 at 30 fps is its real maximum**, and that's what AC310 Studio uses by default.

**How do I change exposure, brightness or white balance on the AC310?**
On the **Image** page. Turn **Auto** off to set exposure or white balance by hand. The settings are stored in the camera, so every app uses them.

**My AC310 picture is too dark / too bright in Zoom or Teams.**
Set exposure and brightness on the **Image** page, or pick the **Low light** profile. Those settings carry over to every app.

**Can I zoom in or crop the AC310's wide view?**
Yes. Use **Framing** for digital zoom with pan and tilt, or set **Field of view** to *Fill* on **Lens correction**. Use the **Corrected camera** to get the result in other apps.

**Why can't I see the preview? It says "Another app is using the camera".**
Windows normally lets only one app read the camera at a time. Close the other app, or turn on **Corrected camera** and pick **AC310 Studio Camera** in that app; then both work at once.

**Do I need OBS Studio?**
No. On Windows 11, AC310 Studio installs its own camera, **AC310 Studio Camera**. OBS is only used if you want it, or on Windows 10, where AC310 Studio feeds OBS Virtual Camera instead.

**How do I blur or replace my background on the AOC AC310?**
Open **Background**, pick Blur, Image, Video or Colour, then select **AC310 Studio Camera** in your video app. It works without a green screen; with one, switch the cut-out to **Real green screen**.

**Can the AC310 follow my face?**
Yes: turn on **Follow my face** on **Face & masks**. It zooms and pans digitally to keep you framed, which works well because the AC310 captures a wide 1440p picture.

**Can I use my own mask or overlay?**
Yes. On **Face & masks**, click **Your own** and pick a PNG, then choose where it sits (eyes, head, nose, mouth, chin or the whole face). Logos and name tags are on **Overlays**.

**Does it need to stay running?**
No. Hardware settings live in the camera. The tray helper only re-applies them after the camera is unplugged or the PC wakes, and starts the corrected picture when an app opens AC310 Studio Camera. You can switch it off (Settings → Background → *Nothing*).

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
native\build.bat          # builds the AC310 Studio Camera DLL (Visual Studio 2022 Build Tools + Windows 11 SDK)
python -m PyInstaller --noconfirm --windowed --name "AC310 Studio" --icon ui/icon.ico --add-data "ui;ui" --add-data "assets;assets" --add-data "models;models" --add-binary "native/ac310cam.dll;native" --hidden-import comtypes.stream --collect-binaries onnxruntime --exclude-module tkinter app.py
```

<details>
<summary>Project layout</summary>

| File | Purpose |
| --- | --- |
| `app.py` | Entry point and process modes (`--ui`, `--tray`, `--startup`, `--apply`, `--vcam`); the window's API |
| `uvc.py` | Hardware controls through DirectShow (IAMVideoProcAmp / IAMCameraControl) |
| `lens.py` | Fisheye model, remap tables, looks and checkerboard calibration |
| `engine.py` | Capture, processing pipeline, live preview stream, snapshots, recording |
| `fx.py` | Looks, effects, face tracking, AI background (MODNet), chroma key, masks and overlays |
| `nativecam.py` | Installs and feeds AC310 Studio Camera |
| `native/ac310cam.cpp` | AC310 Studio Camera: a Media Foundation virtual camera source (Windows 11) |
| `vcam.py` | Feeds the OBS Virtual Camera driver (optional) |
| `updater.py` | Self-update from GitHub releases with SHA-256 verification |
| `tools/gen_assets.py` | Draws the built-in masks and backgrounds |
| `models/` | YuNet face detector (MIT) and MODNet portrait matting (Apache-2.0) |
| `service.py` | Tray helper (pure ctypes: no web engine, no OpenCV) |
| `config.py` | Settings and profiles (`%APPDATA%\AC310 Studio\config.json`) |
| `winframe.py` | Window resizing and snapping |
| `ui/` | Interface (HTML / CSS / JS) |

</details>

---

<sub>AC310 Studio is an independent, unofficial project and is not affiliated with or endorsed by AOC or TPV Technology. “AOC” and “AC310” are used only to identify compatible hardware. OBS Studio is a trademark of its respective owners. The screenshots use a test pattern in place of a camera feed. Face detection: [YuNet](https://github.com/opencv/opencv_zoo) (MIT). Background removal: [MODNet](https://github.com/ZHKKKe/MODNet) (Apache-2.0).</sub>

<sub>Keywords: AOC AC310 software, AOC AC310 driver, AOC AC310 webcam app, AOC AC310 fisheye fix, AOC AC310 settings, AOC webcam software, AOC 2K webcam software, AOC QHD webcam, webcam AC310, AC310 webcam driver Windows 11, webcam fisheye correction Windows, remove webcam fisheye distortion, wide angle webcam distortion fix, webcam lens correction, webcam barrel distortion, webcam exposure settings Windows, webcam white balance control, webcam digital zoom software, webcam virtual camera fisheye, OBS virtual camera without OBS, Windows 11 virtual camera, webcam background blur, virtual background without green screen, AI background removal webcam, webcam face tracking auto framing, webcam AR masks, webcam filters and effects, webcam name tag overlay, Zoom webcam fisheye fix, Teams webcam distortion fix, Discord webcam settings.</sub>
