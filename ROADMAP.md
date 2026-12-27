# AQUILINE Image Viewer roadmap

The primary feature is now a Windows image viewer.

- Open image files from Explorer through Open with and file associations.
- Browse images in their folder using Left and Right.
- Toggle fit to window and actual size with the toolbar or F.
- Zoom at the pointer using the mouse wheel.
- Pan using middle-button drag.
- View WebP and iPhone HEIC/HEIF photos.
- Scan folders recursively for WebP and HEIC/HEIF/HIF files and convert them to PNG or JPEG.
- Save conversions beside originals, generating a new name when an output already exists.
- Batch conversion flags transparency for PNG/APNG and animation for APNG output.
- GIF, WebP and APNG animations play with frame timing and loop settings. Rotated animations can be saved as GIF, WebP or APNG.

Run Start-Image-Viewer.bat. Install-Dependencies.bat installs the image codecs.
Use File associations in the viewer to register it with Windows Open with, then choose it as the default in Explorer.

## Standalone Windows build

Run Build-Image-Viewer.bat to install the build dependencies and generate dist/AQUILINE.exe.
The executable includes Python, Pillow and pillow-heif. In the executable version, preferences are saved under %LOCALAPPDATA%/Image Viewer/settings.json.
Dark mode is available under View and is remembered between sessions.
