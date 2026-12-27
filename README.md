# AQUILINE Image Viewer

A Windows image viewer with animation playback, a floating glass navigation bar, and WebP/iPhone photo conversion.

![AQUILINE app icon](assets/app-icon.png)

## Download and run

Download **AQUILINE.exe** from [Releases](https://github.com/sawamura76/AQUILINE-Image-Viewer/releases/latest) and run it. The single executable includes Python and the image codecs.

## Features

- View common image formats, including WebP and iPhone HEIC/HEIF photos.
- Play animated GIF, WebP and APNG images with frame timing and loop settings.
- Fit images to the window or display actual size, zoom with the wheel, and pan with middle-button drag.
- Browse with arrow keys, click the image to advance, or use the mouse Back button.
- Reset zoom and pan when opening another image.
- Rotate left/right and save. Animated saves support GIF, WebP and APNG.
- Fullscreen slideshow with right-click pause/resume and 5-, 15-, or 30-second presets. Escape exits.
- Floating translucent navigation pill with adjustable blur, darkness, size, button size, and hide delay.
- Reveal the navigation bar by moving near the bottom edge.
- Remember appearance settings and JPEG quality between sessions.
- Scan subfolders for WebP and HEIC/HEIF/HIF files and batch-convert to PNG, JPEG or APNG.
- Flag incompatible animation/transparency conversions and optionally delete verified, successfully converted sources.

## Controls

| Action | Control |
| --- | --- |
| Open image | Ctrl+O |
| Save image | Ctrl+S |
| Previous / next | Left / Right |
| Next image | Left-click the image |
| Previous image | Mouse Back button over the image |
| Zoom | Mouse wheel |
| Pan | Middle-button drag |
| Fit / actual size | F |
| Start / end slideshow | F5 |
| Pause / resume slideshow | Space or right-click menu |
| Exit slideshow | Escape |

## File associations

Keep the executable in its permanent location. Run **Tools > File associations** to register AQUILINE and open Windows Default Apps. Choose AQUILINE for the extensions you want it to open.

## Settings

Use **View > Navigation pill settings** and **View > Dark mode**. The standalone executable saves preferences in %LOCALAPPDATA%/Image Viewer/settings.json.

## Run from source

Requires Python 3.12 or later on Windows.

    python -m pip install -r requirements.txt
    python app.py

You can pass an image path as the first argument.

## Build the standalone executable

Run **Build-Image-Viewer.bat**. The result is **dist/AQUILINE.exe**.

Created by Brian Westgate.
