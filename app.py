import json
import io
import os
import queue
import sys
import tempfile
import threading
import time
import webbrowser
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageTk
try:
    from pillow_heif import register_heif_opener
except ImportError:
    register_heif_opener = None
if register_heif_opener:
    register_heif_opener()
Image.init()
EXTENSIONS = {suffix for suffix, codec in Image.registered_extensions().items() if codec in Image.OPEN}
EXTENSIONS.update({".heic", ".heif", ".hif"})
CONVERT_EXTENSIONS = {".webp", ".heic", ".heif", ".hif"}
BG = "#15191f"
PANEL = "#dce6ef"
TEXT = "#24384d"
APP_NAME = "AQUILINE Image Viewer"
APP_VERSION = "1.0.2"
GITHUB_URL = "https://github.com/sawamura76/AQUILINE-Image-Viewer"


SETTINGS = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Image Viewer" / "settings.json"
            if getattr(sys, "frozen", False) else Path(__file__).resolve().with_name("settings.json"))
PILL_SETTINGS = (
    ("pill_blur", "Blur", 0, 40, 20),
    ("pill_darkness", "Darkness (%)", 0, 100, 71),
    ("pill_size", "Pill size (%)", 50, 175, 100),
    ("pill_button_size", "Button size (%)", 50, 175, 100),
    ("pill_hide_seconds", "Hide after (seconds)", 1, 30, 3),
)


def read_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            bounds = {name: (minimum, maximum) for name, _, minimum, maximum, _ in PILL_SETTINGS}
            return {name: value for name, value in data.items()
                    if (name == "dark_mode" and type(value) is bool) or
                    (type(value) is int and name in bounds and bounds[name][0] <= value <= bounds[name][1]) or
                    (type(value) is int and 1 <= value <= {"jpeg_quality": 100, "slideshow_seconds": 3600}.get(name, 0))}
    except (OSError, ValueError):
        pass
    return {}


def load_image(path):
    if path.suffix.lower() in {".heic", ".heif", ".hif"} and register_heif_opener is None:
        raise OSError("HEIC support needs pillow-heif. Run Install-Dependencies.bat, then restart the viewer.")
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGBA")


class ConversionFlag(ValueError):
    pass


def inspect_image(source):
    with Image.open(source) as image:
        animated = getattr(image, "n_frames", 1) > 1
        transparent = False
        for frame in range(getattr(image, "n_frames", 1)):
            image.seek(frame)
            if image.convert("RGBA").getchannel("A").getextrema()[0] < 255:
                transparent = True
        return animated, transparent


def conversion_warning(animated, transparent, output_format):
    if animated and output_format != "APNG":
        return "Animation: choose APNG to preserve all frames."
    if transparent and output_format == "JPEG":
        return "Transparency: choose PNG or APNG."
    return ""


def convert_image(source, output_format, jpeg_quality=95):
    animated, transparent = inspect_image(source)
    warning = conversion_warning(animated, transparent, output_format)
    if warning:
        raise ConversionFlag(warning)
    suffix = ".jpg" if output_format == "JPEG" else ".png"
    frames, durations = [], []
    loop = 0
    if output_format == "APNG":
        with Image.open(source) as original:
            loop = original.info.get("loop", 0)
            for index in range(getattr(original, "n_frames", 1)):
                original.seek(index)
                frames.append(ImageOps.exif_transpose(original).convert("RGBA"))
                durations.append(original.info.get("duration", 100))
        image = frames[0]
    else:
        image = load_image(source)
    options = {}
    if output_format == "JPEG":
        image = image.convert("RGB")
        options["quality"] = jpeg_quality
    if len(frames) > 1:
        options.update(save_all=True, append_images=frames[1:], duration=durations,
                       loop=loop, disposal=0, blend=0)
    candidate = source.with_suffix(suffix)
    number = 1
    while True:
        try:
            stream = candidate.open("xb")
            break
        except FileExistsError:
            candidate = source.with_name(f"{source.stem} ({number}){suffix}")
            number += 1
    try:
        with stream:
            image.save(stream, format="PNG" if output_format == "APNG" else output_format, **options)
        # Decode every output frame before allowing the source to be deleted.
        with Image.open(candidate) as result:
            if animated and getattr(result, "n_frames", 1) < 2:
                raise OSError("Output did not preserve the animation.")
            for index in range(getattr(result, "n_frames", 1)):
                result.seek(index)
                result.load()
    except Exception:
        candidate.unlink(missing_ok=True)
        raise
    return candidate


def register_windows_app(executable):
    import ctypes
    import winreg

    executable = Path(executable).resolve(strict=True)
    command = f'"{executable}" "%1"'
    icon = f'"{executable}",0'
    separator = chr(92)
    classes = separator.join(("Software", "Classes"))
    progid = "ImageViewer.Image"

    def write(path, name, value, value_type=winreg.REG_SZ):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
            winreg.SetValueEx(key, name, 0, value_type, value)

    def child(parent, *names):
        return separator.join((parent, *names))

    program = child(classes, progid)
    write(program, "", APP_NAME + " image")
    write(program, "FriendlyTypeName", APP_NAME + " image")
    write(child(program, "DefaultIcon"), "", icon)
    write(child(program, "shell", "open", "command"), "", command)
    write(child(program, "Application"), "ApplicationName", APP_NAME)
    write(child(program, "Application"), "ApplicationIcon", icon)

    application = child(classes, "Applications", executable.name)
    write(application, "FriendlyAppName", APP_NAME)
    write(child(application, "DefaultIcon"), "", icon)
    write(child(application, "shell", "open", "command"), "", command)
    capabilities = separator.join(("Software", "AQUILINE", "Capabilities"))
    write(capabilities, "ApplicationName", APP_NAME)
    write(capabilities, "ApplicationDescription", "View, animate, rotate and convert images.")
    write(capabilities, "ApplicationIcon", icon)
    for extension in sorted(EXTENSIONS):
        write(child(classes, extension, "OpenWithProgids"), progid, b"", winreg.REG_NONE)
        write(child(application, "SupportedTypes"), extension, "")
        write(child(capabilities, "FileAssociations"), extension, progid)
    write(separator.join(("Software", "RegisteredApplications")), "AQUILINE", capabilities)
    write(separator.join(("Software", "Microsoft", "Windows", "CurrentVersion", "App Paths", executable.name)),
          "", str(executable))
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


class Converter(tk.Toplevel):
    def __init__(self, viewer):
        super().__init__(viewer)
        self.title("Convert WebP and iPhone photos")
        self.geometry("780x500")
        self.transient(viewer)
        self.paths = []
        self.image_info = {}
        self.row_status = {}
        self.completed = set()
        self.results = queue.Queue()
        self.busy = False
        controls = ttk.Frame(self, padding=12)
        controls.pack(fill="x")
        self.scan_button = ttk.Button(controls, text="Choose folder and scan", command=self.scan)
        self.scan_button.pack(side="left")
        self.format = tk.StringVar(value="PNG")
        format_picker = ttk.Combobox(controls, textvariable=self.format, values=("PNG", "JPEG", "APNG"), state="readonly", width=8)
        format_picker.pack(side="left", padx=12)
        format_picker.bind("<<ComboboxSelected>>", self.update_quality_state)
        self.convert_button = ttk.Button(controls, text="Convert all found", command=self.convert, state="disabled")
        self.convert_button.pack(side="right")
        quality_row = ttk.Frame(self, padding=(12, 0, 12, 8))
        quality_row.pack(fill="x")
        ttk.Label(quality_row, text="JPEG quality").pack(side="left")
        self.jpeg_quality = tk.StringVar(value=str(viewer.settings.get("jpeg_quality", 95)))
        self.jpeg_quality.trace_add("write", self.remember_quality)
        self.quality_input = ttk.Spinbox(quality_row, from_=1, to=100, increment=1,
                                         textvariable=self.jpeg_quality, width=5, state="disabled")
        self.quality_input.pack(side="left", padx=8)
        ttk.Label(quality_row, text="1–100 · Lower quality gives smaller files. Higher quality retains more detail.").pack(side="left")
        ttk.Label(self, text="PNG preserves transparency. APNG preserves animation and transparency. Outputs are saved beside sources.").pack(anchor="w", padx=12)
        self.delete_sources = tk.BooleanVar(value=False)
        self.delete_checkbox = ttk.Checkbutton(self, text="Delete source files after successful conversion (permanent)",
                                              variable=self.delete_sources)
        self.delete_checkbox.pack(anchor="w", padx=12, pady=(6, 0))
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        self.list = tk.Listbox(frame, selectmode="extended")
        scrollbar = ttk.Scrollbar(frame, command=self.list.yview)
        self.list.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True)
        self.status = ttk.Label(self, text="Scan for .webp, .heic, .heif and .hif images.", padding=12)
        self.status.pack(fill="x")
        self.protocol("WM_DELETE_WINDOW", self.close)
        viewer.apply_theme()
        self.poll_job = self.after(80, self.poll)
        self.bind("<Destroy>", self.cancel_poll, add=True)

    def set_busy(self, busy):
        self.busy = busy
        self.scan_button.configure(state="disabled" if busy else "normal")
        self.convert_button.configure(state="normal" if self.paths and not busy else "disabled")
        self.delete_checkbox.configure(state="disabled" if busy else "normal")
        self.update_quality_state()

    def remember_quality(self, *_):
        try:
            value = int(self.jpeg_quality.get())
        except ValueError:
            return
        if 1 <= value <= 100:
            self.master.save_setting("jpeg_quality", value)

    def update_quality_state(self, _=None):
        self.quality_input.configure(state="normal" if self.format.get() == "JPEG" and not self.busy else "disabled")
        if _ is not None:
            self.row_status = {path: status for path, status in self.row_status.items() if path in self.completed}
        self.refresh_listing()

    def refresh_listing(self):
        self.list.delete(0, "end")
        for path in self.paths:
            info = self.image_info.get(path)
            warning = conversion_warning(*info, self.format.get()) if isinstance(info, tuple) else (info or "")
            status = self.row_status.get(path, "")
            flags = []
            if isinstance(info, tuple):
                if info[0]:
                    flags.append("ANIMATED")
                if info[1]:
                    flags.append("TRANSPARENT")
            detail = status if path in self.completed else warning or status
            self.list.insert("end", f"{' / '.join(flags)}  {path}" + (f"  —  {detail}" if detail else ""))

    def scan(self):
        folder = filedialog.askdirectory(parent=self)
        if not folder:
            return
        self.set_busy(True)
        self.status.configure(text="Scanning…")
        self.paths = []
        self.image_info.clear()
        self.row_status.clear()
        self.completed.clear()
        self.list.delete(0, "end")

        def run():
            paths, errors = [], []
            for directory, _, files in os.walk(folder, onerror=lambda error: errors.append(str(error))):
                paths.extend(Path(directory) / name for name in files if Path(name).suffix.lower() in CONVERT_EXTENSIONS)
            info = {}
            for path in paths:
                try:
                    info[path] = inspect_image(path)
                except Exception as error:
                    info[path] = f"Cannot read image: {error}"
            self.results.put(("scan", (sorted(paths), info), errors))
        threading.Thread(target=run, daemon=True).start()

    def convert(self):
        output_format = self.format.get()
        jpeg_quality = 95
        if output_format == "JPEG":
            try:
                jpeg_quality = int(self.jpeg_quality.get())
                if not 1 <= jpeg_quality <= 100:
                    raise ValueError
            except ValueError:
                messagebox.showerror("JPEG quality", "Enter a whole number from 1 to 100.", parent=self)
                self.quality_input.focus_set()
                return
        self.set_busy(True)
        paths = tuple(path for path in self.paths if path not in self.completed)
        delete_sources = self.delete_sources.get()

        def run():
            converted = flagged = deleted = failed = 0
            errors = []
            for index, path in enumerate(paths, 1):
                try:
                    before = path.stat()
                    destination = convert_image(path, output_format, jpeg_quality)
                except ConversionFlag as error:
                    flagged += 1
                    self.results.put(("item", path, (str(error), False)))
                except Exception as error:
                    failed += 1
                    errors.append(f"{path}: {error}")
                    self.results.put(("item", path, (f"Failed: {error}", False)))
                else:
                    converted += 1
                    status = f"Converted to {destination.name}"
                    if delete_sources:
                        try:
                            after = path.stat()
                            if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
                                raise OSError("Source changed during conversion")
                            path.unlink()
                            deleted += 1
                            status += "; source deleted"
                        except OSError as error:
                            status += f"; source retained: {error}"
                            errors.append(f"{path}: converted, source retained: {error}")
                    self.results.put(("item", path, (status, True)))
                self.results.put(("progress", index, len(paths)))
            self.results.put(("done", (converted, flagged, failed, deleted), errors))
        threading.Thread(target=run).start()

    def poll(self):
        for _ in range(64):
            try:
                kind, value, extra = self.results.get_nowait()
            except queue.Empty:
                break
            if kind == "item":
                status, complete = extra
                self.row_status[value] = status
                if complete:
                    self.completed.add(value)
                self.refresh_listing()
                continue
            if kind == "progress":
                self.status.configure(text=f"Converting {value} of {extra}…")
                continue
            self.set_busy(False)
            if kind == "scan":
                self.paths, self.image_info = value
                self.refresh_listing()
                self.convert_button.configure(state="normal" if self.paths else "disabled")
                self.status.configure(text=f"Found {len(self.paths)} images. {len(extra)} folders unavailable.")
            else:
                converted, flagged, failed, deleted = value
                self.convert_button.configure(state="normal" if any(path not in self.completed for path in self.paths) else "disabled")
                self.status.configure(text=f"Converted {converted} · Flagged {flagged} · Failed {failed} · Sources deleted {deleted}")
            if extra:
                messagebox.showwarning("Details", "\n".join(extra), parent=self)
        self.poll_job = self.after(80, self.poll)

    def cancel_poll(self, event):
        if event.widget == self:
            self.after_cancel(self.poll_job)

    def close(self):
        if self.busy:
            self.bell()
        else:
            self.destroy()


class Viewer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1120x790")
        self.minsize(640, 400)
        self.configure(bg=BG)
        self.settings = read_settings()
        self.dark_mode = tk.BooleanVar(value=self.settings.get("dark_mode", False))
        self.slideshow_job = None
        self.slideshow_active = False
        self.slideshow_paused = False
        self.interval = tk.StringVar(value="5")
        self.image = None
        self.animation_source = None
        self.animation_data = None
        self.animation_job = None
        self.animation_first_frame = 0
        self.animation_repeats = 0
        self.animation_loop_limit = 0
        self.rotation = 0
        self.path = None
        self.paths = []
        self.scale = 1.0
        self.fit = True
        self.offset = [0.0, 0.0]
        self.drag = None
        self.image_click = None
        self.last_canvas_resize = 0.0
        self.converter = None
        self.pill_settings_window = None
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Open image...", command=self.choose_image, accelerator="Ctrl+O")
        file_menu.add_command(label="Open folder...", command=self.choose_folder)
        file_menu.add_command(label="Save image as...", command=self.save_image, accelerator="Ctrl+S")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.close)
        menu.add_cascade(label="File", menu=file_menu)
        view_menu = tk.Menu(menu, tearoff=False)
        view_menu.add_command(label="Fit / Actual size", command=self.toggle_fit, accelerator="F")
        view_menu.add_command(label="Slideshow", command=self.toggle_slideshow, accelerator="F5")
        view_menu.add_separator()
        view_menu.add_checkbutton(label="Dark mode", variable=self.dark_mode, command=self.toggle_dark_mode)
        view_menu.add_command(label="Navigation pill settings...", command=self.open_pill_settings)
        menu.add_cascade(label="View", menu=view_menu)
        tools_menu = tk.Menu(menu, tearoff=False)
        tools_menu.add_command(label="Convert images...", command=self.open_converter)
        tools_menu.add_command(label="File associations...", command=self.register_associations)
        menu.add_cascade(label="Tools", menu=tools_menu)
        menu_bar = tk.Frame(self, bg=PANEL)
        menu_bar.pack(side="top", fill="x")
        self.menu_bar = menu_bar
        self.top_buttons = {}
        self.top_menus = {}
        for label, dropdown in (("File", file_menu), ("View", view_menu), ("Tools", tools_menu)):
            button = tk.Button(menu_bar, text=label, bg=PANEL, fg=TEXT,
                               activebackground="#bfd5eb", relief="flat", borderwidth=0,
                               padx=10, pady=4)
            button.configure(command=lambda item=button, popup=dropdown: self.open_top_menu(item, popup))
            button.pack(side="left")
            self.top_buttons[label] = button
            self.top_menus[label] = dropdown
        toolbar = tk.Frame(self, bg=PANEL, pady=5)
        toolbar.pack(side="bottom", fill="x")
        self.toolbar = toolbar
        controls = tk.Frame(toolbar, bg=PANEL)
        controls.pack(fill="x")
        controls.columnconfigure(0, weight=1, uniform="toolbar_side")
        controls.columnconfigure(2, weight=1, uniform="toolbar_side")
        left_controls = tk.Frame(controls, bg=PANEL)
        left_controls.grid(row=0, column=0, sticky="e")
        right_controls = tk.Frame(controls, bg=PANEL)
        right_controls.grid(row=0, column=2, sticky="w")
        self.toolbar_buttons = []
        self.icon_art = {}
        self.overlay_offset = 0
        self.overlay_hide_job = None
        self.overlay_slide_job = None
        self.overlay_bounds = None
        self.navigation_reveal_height = 120
        self.overlay_hits = []
        self.overlay_hover = None
        self.overlay_press = None
        self.rendered_region = None
        self.icons = {name: self.make_icon(name) for name in
                      ("zoom_out", "zoom_in", "fit", "previous", "play", "pause", "next",
                       "rotate_left", "rotate_right", "save")}
        for icon, label, action in (
            ("zoom_out", "Zoom out", lambda: self.zoom_center(-120)),
            ("zoom_in", "Zoom in", lambda: self.zoom_center(120)),
            ("fit", "Fit / Actual size (F)", self.toggle_fit),
            ("previous", "Previous image (Left)", lambda: self.navigate(-1)),
        ):
            self.control_button(left_controls, icon, label, action).pack(side="left", padx=1)
        self.play_button = self.control_button(controls, "play", "Start / Stop slideshow (F5)", self.toggle_slideshow)
        self.play_button.grid(row=0, column=1, padx=2)
        self.control_button(right_controls, "next", "Next image (Right)", lambda: self.navigate(1)).pack(side="left", padx=1)
        self.control_button(right_controls, "rotate_left", "Rotate left 90 degrees", lambda: self.rotate_image(90)).pack(side="left", padx=(5, 1))
        self.control_button(right_controls, "rotate_right", "Rotate right 90 degrees", lambda: self.rotate_image(-90)).pack(side="left", padx=1)
        self.save_button = self.control_button(right_controls, "save", "Save image (Ctrl+S)", self.save_image)
        self.save_button.pack(side="left", padx=(4, 1))
        self.save_button.configure(state="disabled")
        toolbar.pack_forget()
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.canvas.bind("<Motion>", self.show_navigation)
        self.canvas.bind("<MouseWheel>", self.zoom)
        self.canvas.bind("<ButtonPress-2>", self.start_pan)
        self.canvas.bind("<B2-Motion>", self.pan)
        self.canvas.bind("<Button-3>", self.show_slideshow_menu)
        self.canvas.bind("<ButtonPress-1>", self.begin_image_click)
        self.canvas.bind("<ButtonRelease-1>", self.end_image_click)
        self.install_mouse_back()
        self.slideshow_menu = tk.Menu(self, tearoff=False)
        self.slideshow_menu.add_command(label="Pause slideshow", command=self.pause_slideshow)
        self.slideshow_menu.add_separator()
        for seconds in (5, 15, 30):
            self.slideshow_menu.add_radiobutton(label=f"{seconds} seconds", variable=self.interval,
                                                value=str(seconds), command=self.update_interval)
        self.slideshow_menu.add_separator()
        self.slideshow_menu.add_command(label="End slideshow (Esc)", command=self.stop_slideshow)
        self.bind("<Left>", lambda _: self.navigate(-1))
        self.bind("<Right>", lambda _: self.navigate(1))
        self.bind("<Control-o>", lambda _: self.choose_image())
        self.bind("<Control-s>", lambda _: self.save_image())
        self.bind("<f>", lambda _: self.toggle_fit())
        self.bind("<F5>", lambda _: self.toggle_slideshow())
        self.bind("<Escape>", lambda _: self.stop_slideshow())
        self.bind("<space>", self.space_slideshow)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.apply_theme()
        self.show_navigation()
        icon_path = Path(__file__).resolve().parent / "assets" / "app-icon.ico"
        if icon_path.exists():
            self.iconbitmap(default=str(icon_path))
        if len(sys.argv) > 1:
            self.after(100, lambda: self.open_path(Path(sys.argv[1])))

    def open_top_menu(self, button, dropdown):
        try:
            dropdown.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            dropdown.grab_release()

    def make_icon(self, name):
        # Draw at 4x resolution for smooth edges on the toolbar.
        image = Image.new("RGBA", (160, 160))
        draw = ImageDraw.Draw(image)
        blue = "#737983" if self.dark_mode.get() else "#2863ba"
        if name in ("play", "pause", "previous", "next"):
            draw.ellipse((12, 12, 148, 148), fill=blue)
            if name == "pause":
                draw.rounded_rectangle((56, 46, 72, 114), radius=3, fill="white")
                draw.rounded_rectangle((88, 46, 104, 114), radius=3, fill="white")
            elif name == "previous":
                draw.polygon(((98, 44), (98, 116), (51, 80)), fill="white")
            else:
                draw.polygon(((65, 44), (65, 116), (112, 80)), fill="white")
        elif name.startswith("zoom"):
            draw.ellipse((22, 18, 104, 100), outline=blue, width=10)
            draw.line((95, 94, 135, 134), fill=blue, width=14)
            draw.line((42, 59, 84, 59), fill=blue, width=8)
            if name == "zoom_in":
                draw.line((63, 38, 63, 80), fill=blue, width=8)
        elif name == "save":
            draw.polygon(((28, 24), (116, 24), (136, 44), (136, 136), (24, 136), (24, 28)), fill=blue)
            draw.rectangle((48, 24, 108, 65), fill="white")
            draw.rectangle((87, 30, 100, 58), fill=blue)
            draw.rounded_rectangle((44, 82, 116, 136), radius=4, fill="white")
            draw.line((56, 99, 104, 99), fill=blue, width=5)
            draw.line((56, 114, 104, 114), fill=blue, width=5)
        elif name.startswith("rotate"):
            draw.arc((34, 35, 128, 131), start=205, end=495, fill=blue, width=11)
            draw.polygon(((21, 49), (59, 51), (38, 80)), fill=blue)
            if name == "rotate_right":
                image = ImageOps.mirror(image)
        else:
            draw.rounded_rectangle((29, 40, 131, 120), radius=5, outline=blue, width=8)
            for points in (
                (16, 56, 16, 24, 48, 24),
                (112, 24, 144, 24, 144, 56),
                (16, 104, 16, 136, 48, 136),
                (112, 136, 144, 136, 144, 104),
            ):
                draw.line(points, fill=blue, width=7)
        size = 60 if name in ("play", "pause") else 40
        artwork = image.resize((size, size), Image.Resampling.LANCZOS)
        self.icon_art[name] = artwork
        return ImageTk.PhotoImage(artwork, master=self)

    def control_button(self, parent, icon, label, action):
        width, height = (79, 73) if icon in ("play", "pause") else (52, 48)
        button = tk.Button(parent, image=self.icons[icon], command=action, bg=PANEL,
                           activebackground="#bfd5eb", relief="flat", borderwidth=0,
                           highlightthickness=1, highlightbackground=PANEL, padx=0, pady=0,
                           width=width, height=height,
                           takefocus=True)
        button.tooltip_job = None
        button.icon_name = icon
        button.tooltip_label = label
        self.toolbar_buttons.append(button)
        button.tooltip = None

        def hide(_=None):
            if button.tooltip_job:
                button.after_cancel(button.tooltip_job)
                button.tooltip_job = None
            if button.tooltip:
                button.tooltip.destroy()
                button.tooltip = None

        def show():
            button.tooltip_job = None
            tip = tk.Toplevel(button)
            tip.overrideredirect(True)
            tip.geometry(f"+{button.winfo_rootx()}+{button.winfo_rooty()-30}")
            tk.Label(tip, text=label, bg="#343b46" if self.dark_mode.get() else "#ffffe1",
                     fg="#e5edf7" if self.dark_mode.get() else "#24384d",
                     relief="solid", borderwidth=1, padx=6, pady=3).pack()
            button.tooltip = tip

        def enter(_):
            button.configure(bg="#3d434d" if self.dark_mode.get() else "#bfd5eb")
            button.tooltip_job = button.after(500, show)

        def leave(event):
            button.configure(bg=PANEL)
            hide(event)

        button.bind("<Enter>", enter)
        button.bind("<Leave>", leave)
        button.bind("<ButtonPress-1>", hide)
        button.bind("<Destroy>", hide)
        return button

    def save_setting(self, name, value):
        self.settings[name] = value
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            temporary = SETTINGS.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
            temporary.replace(SETTINGS)
        except OSError as error:
            messagebox.showerror("Could not save settings", str(error), parent=self)

    def toggle_dark_mode(self):
        self.save_setting("dark_mode", self.dark_mode.get())
        self.apply_theme()

    def apply_theme(self):
        global PANEL, TEXT
        dark = self.dark_mode.get()
        PANEL = "#252b35" if dark else "#dce6ef"
        TEXT = "#e5edf7" if dark else "#24384d"
        hover = "#3d434d" if dark else "#bfd5eb"
        field = "#171c24" if dark else "#ffffff"
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=PANEL, foreground=TEXT, fieldbackground=field)
        style.configure("TCombobox", fieldbackground=field, foreground=TEXT)
        style.configure("TSpinbox", fieldbackground=field, foreground=TEXT, insertcolor=TEXT,
                        arrowcolor=TEXT, background=PANEL)
        style.configure("TCombobox", arrowcolor=TEXT)
        style.map("TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", TEXT)])
        style.map("TButton", background=[("disabled", PANEL), ("pressed", hover), ("active", hover)],
                  foreground=[("disabled", "#7e8794"), ("pressed", TEXT), ("active", TEXT)])
        style.map("TCheckbutton", background=[("active", hover), ("!active", PANEL)],
                  foreground=[("disabled", "#7e8794"), ("active", TEXT), ("!active", TEXT)],
                  indicatorbackground=[("selected", hover), ("active", field), ("!active", field)],
                  indicatorforeground=[("selected", TEXT)])
        style.configure("TCombobox", selectbackground=hover, selectforeground=TEXT)
        style.configure("TSpinbox", selectbackground=hover, selectforeground=TEXT)
        self.option_add("*TCombobox*Listbox.background", field)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", hover)
        self.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        style.map("TSpinbox", fieldbackground=[("disabled", PANEL)], foreground=[("disabled", "#7e8794")])

        def update(widget):
            if isinstance(widget, ttk.Label):
                widget.configure(background=PANEL, foreground=TEXT)
            elif isinstance(widget, tk.Canvas):
                widget.configure(bg=BG)
            elif isinstance(widget, tk.Menu):
                widget.configure(bg=PANEL, fg=TEXT, activebackground=hover, activeforeground=TEXT)
            elif isinstance(widget, (tk.Button, tk.Menubutton)):
                widget.configure(bg=PANEL, fg=TEXT, activebackground=hover, activeforeground=TEXT,
                                 highlightbackground=PANEL)
            elif isinstance(widget, tk.Listbox):
                widget.configure(bg=field, fg=TEXT, selectbackground="#3469ac", selectforeground="white")
            elif isinstance(widget, (tk.Frame, tk.Label, tk.Toplevel)):
                widget.configure(bg=PANEL)
                if isinstance(widget, tk.Label):
                    widget.configure(fg=TEXT)
                if isinstance(widget, tk.Toplevel):
                    self.theme_titlebar(widget, dark)
            for child in widget.winfo_children():
                update(child)

        update(self)
        self.theme_titlebar(self, dark)
        self.icons.update({name: self.make_icon(name) for name in self.icons})
        for widget in self.toolbar_buttons:
            widget.configure(image=self.icons[widget.icon_name])
        self.play_button.configure(image=self.icons["pause" if self.slideshow_active and not self.slideshow_paused else "play"])
        self.draw_navigation()

    def theme_titlebar(self, window, dark):
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes
        window.update_idletasks()
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        handle = user32.GetParent(window.winfo_id())
        enabled = wintypes.BOOL(dark)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(handle), 20,
                                                  ctypes.byref(enabled), ctypes.sizeof(enabled))

    def update_interval(self, _=None):
        try:
            seconds = int(self.interval.get())
            if not 1 <= seconds <= 3600:
                raise ValueError
        except ValueError:
            self.interval.set(str(self.settings.get("slideshow_seconds", 5)))
            return
        self.save_setting("slideshow_seconds", seconds)
        if self.slideshow_active:
            self.schedule_slide()

    def space_slideshow(self, event):
        if self.slideshow_active:
            self.pause_slideshow()
        else:
            self.toggle_slideshow()

    def mouse_navigate(self, delta):
        self.navigate(delta)
        if self.slideshow_active:
            self.schedule_slide()

    def canvas_resized(self, _):
        self.image_click = None
        self.last_canvas_resize = time.monotonic()
        self.render()

    def begin_image_click(self, event):
        self.image_click = None
        self.overlay_press = None
        if self.over_navigation(event.x, event.y):
            self.overlay_press = self.navigation_hit(event.x, event.y)
            return
        # Maximizing can move the canvas underneath a title-bar double-click.
        if time.monotonic() - self.last_canvas_resize >= 0.2:
            self.image_click = (event.x_root, event.y_root)

    def end_image_click(self, event):
        overlay_press, self.overlay_press = self.overlay_press, None
        if overlay_press is not None:
            if overlay_press >= 0 and self.navigation_hit(event.x, event.y) == overlay_press:
                self.toolbar_buttons[overlay_press].invoke()
            self.show_navigation()
            return
        if self.over_navigation(event.x, event.y):
            return
        press, self.image_click = self.image_click, None
        if press is None or time.monotonic() - self.last_canvas_resize < 0.2:
            return
        x, y = press
        if max(abs(event.x_root - x), abs(event.y_root - y)) <= 5:
            if 0 <= event.x < self.canvas.winfo_width() and 0 <= event.y < self.canvas.winfo_height():
                self.mouse_navigate(1)

    def install_mouse_back(self):
        if sys.platform != "win32":
            self.canvas.bind("<Button-4>", lambda _: self.mouse_navigate(-1))
            return
        # Read the button from Tk's event loop without replacing a native window procedure.
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        self.mouse_back_key = user32.GetAsyncKeyState
        self.mouse_back_key.argtypes = [ctypes.c_int]
        self.mouse_back_key.restype = ctypes.c_short
        self.mouse_back_foreground = user32.GetForegroundWindow
        self.mouse_back_foreground.argtypes = []
        self.mouse_back_foreground.restype = wintypes.HWND
        get_ancestor = user32.GetAncestor
        get_ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
        get_ancestor.restype = wintypes.HWND
        self.mouse_back_window = get_ancestor(self.canvas.winfo_id(), 2)
        self.mouse_back_was_down = False
        self.mouse_back_armed = False
        self.mouse_back_job = self.after(25, self.poll_mouse_back)
        self.canvas.bind("<Destroy>", self.stop_mouse_back, add=True)

    def poll_mouse_back(self):
        self.mouse_back_job = None
        down = bool(self.mouse_back_key(0x05) & 0x8000)
        x, y = self.winfo_pointerxy()
        over_image = (self.mouse_back_foreground() == self.mouse_back_window
                      and self.winfo_containing(x, y) == self.canvas)
        if down and not self.mouse_back_was_down:
            self.mouse_back_armed = over_image
        if not over_image:
            self.mouse_back_armed = False
        if not down and self.mouse_back_was_down:
            armed = self.mouse_back_armed
            self.mouse_back_armed = False
            if armed:
                self.mouse_navigate(-1)
        self.mouse_back_was_down = down
        self.mouse_back_job = self.after(25, self.poll_mouse_back)

    def stop_mouse_back(self, event):
        if event.widget == self.canvas and self.mouse_back_job:
            self.after_cancel(self.mouse_back_job)
            self.mouse_back_job = None

    def toggle_slideshow(self):
        if self.slideshow_active:
            self.stop_slideshow()
            return
        if not self.path:
            self.choose_image()
        if not self.path:
            return
        self.update_interval()
        self.slideshow_active = True
        self.slideshow_paused = False
        for widget in (self.menu_bar, self.toolbar):
            widget.pack_forget()
        self.fit = True
        self.offset = [0.0, 0.0]
        self.attributes("-fullscreen", True)
        self.play_button.configure(image=self.icons["pause"])
        self.render()
        self.schedule_slide()

    def schedule_slide(self):
        if self.slideshow_job:
            self.after_cancel(self.slideshow_job)
        self.slideshow_job = None
        if self.slideshow_active and not self.slideshow_paused:
            self.slideshow_job = self.after(int(self.interval.get()) * 1000, self.next_slide)

    def next_slide(self):
        self.slideshow_job = None
        if self.slideshow_active and not self.slideshow_paused:
            self.navigate(1)
            if self.slideshow_active:
                self.schedule_slide()

    def pause_slideshow(self):
        if not self.slideshow_active:
            return
        self.slideshow_paused = not self.slideshow_paused
        self.play_button.configure(image=self.icons["play" if self.slideshow_paused else "pause"])
        self.schedule_slide()

    def show_slideshow_menu(self, event):
        if not self.slideshow_active:
            return
        self.slideshow_menu.entryconfigure(0, label="Resume slideshow" if self.slideshow_paused else "Pause slideshow")
        try:
            self.slideshow_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.slideshow_menu.grab_release()

    def stop_slideshow(self):
        was_active = self.slideshow_active
        self.slideshow_active = False
        self.slideshow_paused = False
        if self.slideshow_job:
            self.after_cancel(self.slideshow_job)
            self.slideshow_job = None
        self.attributes("-fullscreen", False)
        if was_active:
            self.slideshow_menu.unpost()
            self.menu_bar.pack(side="top", fill="x", before=self.canvas)
            self.show_navigation()
        self.play_button.configure(image=self.icons["play"])

    def zoom_center(self, delta):
        from types import SimpleNamespace
        self.zoom(SimpleNamespace(delta=delta, x=self.canvas.winfo_width() / 2,
                                  y=self.canvas.winfo_height() / 2))

    def rotate_image(self, degrees):
        if self.image is None:
            return
        self.image = self.image.transpose(Image.Transpose.ROTATE_90 if degrees > 0
                                          else Image.Transpose.ROTATE_270)
        self.rotation = (self.rotation + degrees) % 360
        self.offset = [0.0, 0.0]
        self.render()

    def save_image(self):
        playing = self.animation_job is not None
        if playing:
            self.after_cancel(self.animation_job)
            self.animation_job = None
        try:
            self.save_current_image()
        finally:
            if playing and self.animation_source and self.animation_job is None:
                self.schedule_animation_frame()

    def save_current_image(self):
        if self.image is None:
            return
        self.stop_slideshow()
        formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
                   ".webp": "WEBP", ".gif": "GIF", ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF"}
        suffix = self.path.suffix.lower()
        default_name = self.path.name if suffix in formats else self.path.stem + ".png"
        filename = filedialog.asksaveasfilename(
            parent=self, title="Save image", initialdir=str(self.path.parent),
            initialfile=default_name, defaultextension=suffix if suffix in formats else ".png",
            confirmoverwrite=True, filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg"),
                                             ("WebP", "*.webp"), ("Bitmap", "*.bmp"),
                                             ("TIFF", "*.tif *.tiff"), ("GIF", "*.gif")])
        if not filename:
            return
        destination = Path(filename)
        output_format = formats.get(destination.suffix.lower())
        if output_format is None:
            messagebox.showerror("Save image", "Choose a PNG, JPEG, WebP, GIF, BMP or TIFF filename.", parent=self)
            return
        if self.animation_source and output_format not in ("PNG", "WEBP", "GIF"):
            messagebox.showerror("Save animation", "Choose PNG (APNG), WebP or GIF to preserve animation.", parent=self)
            return
        image = self.image
        options = {}
        if output_format in ("JPEG", "BMP"):
            image = Image.new("RGB", self.image.size, "white")
            image.paste(self.image, mask=self.image.getchannel("A"))
        if output_format == "JPEG":
            options["quality"] = self.settings.get("jpeg_quality", 95)
        if output_format == "WEBP":
            options["lossless"] = True
        if self.animation_source:
            frames, durations = [], []
            # A separate decoder keeps the live playback position intact during saving.
            with Image.open(io.BytesIO(self.animation_data)) as source:
                first = 1 if source.info.get("default_image", False) else 0
                for index in range(first, source.n_frames):
                    source.seek(index)
                    frame = ImageOps.exif_transpose(source).convert("RGBA")
                    if self.rotation:
                        frame = frame.rotate(self.rotation, expand=True)
                    frames.append(frame)
                    durations.append(source.info.get("duration", 100))
            image = frames[0]
            loops = self.animation_loop_limit
            if output_format == "GIF" and loops:
                loops -= 1
            options.update(save_all=True, append_images=frames[1:], duration=durations, loop=loops)
            if output_format == "PNG":
                options.update(disposal=0, blend=0)
            elif output_format == "GIF":
                options["disposal"] = 2
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".image-viewer-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                image.save(stream, format=output_format, **options)
            temporary.replace(destination)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save image", str(error), parent=self)
            return
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        self.open_path(destination)

    def close(self):
        if self.converter and self.converter.winfo_exists() and self.converter.busy:
            self.bell()
            return
        self.stop_slideshow()
        self.stop_animation()
        for job in (self.overlay_hide_job, self.overlay_slide_job):
            if job:
                self.after_cancel(job)
        self.destroy()

    def choose_image(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Images", " ".join("*" + ext for ext in sorted(EXTENSIONS))), ("All files", "*.*")])
        if path:
            self.open_path(Path(path))

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self)
        if folder:
            try:
                paths = self.folder_images(Path(folder))
                if paths:
                    self.open_path(paths[0])
                else:
                    messagebox.showinfo("Images", "No supported images in this folder.", parent=self)
            except OSError as error:
                messagebox.showerror("Could not open folder", str(error), parent=self)

    def folder_images(self, folder):
        return sorted((path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in EXTENSIONS), key=lambda path: path.name.casefold())

    def open_path(self, path):
        animation = None
        try:
            path = path.resolve()
            image = load_image(path)
            paths = self.folder_images(path.parent)
            with Image.open(path) as source:
                if source.format in ("GIF", "WEBP", "PNG") and getattr(source, "n_frames", 1) > 1:
                    animation_data = path.read_bytes()
                    animation = Image.open(io.BytesIO(animation_data))
                    first = 1 if animation.info.get("default_image", False) else 0
                    loops = animation.info.get("loop", 1)
                    if animation.format == "GIF" and loops:
                        loops += 1 if "loop" in animation.info else 0
                    animation.seek(first)
                    image = ImageOps.exif_transpose(animation).convert("RGBA")
        except Exception as error:
            if animation:
                animation.close()
            self.stop_slideshow()
            messagebox.showerror("Could not open image", f"{path}\n\n{error}", parent=self)
            return
        self.stop_animation()
        self.rotation = 0
        self.animation_source = animation
        if animation:
            self.animation_data = animation_data
            self.animation_first_frame = first
            self.animation_loop_limit = loops
            self.animation_repeats = 0
        self.image, self.path, self.paths = image, path, paths
        self.fit = True
        self.scale = 1.0
        self.save_button.configure(state="normal")
        self.offset = [0.0, 0.0]
        self.render()
        self.title(f"{path.name} - {APP_NAME}")
        if animation:
            self.schedule_animation_frame()

    def stop_animation(self):
        if self.animation_job:
            self.after_cancel(self.animation_job)
            self.animation_job = None
        if self.animation_source:
            self.animation_source.close()
            self.animation_source = None
        self.animation_data = None

    def schedule_animation_frame(self):
        duration = self.animation_source.info.get("duration", 100)
        self.animation_job = self.after(max(10, round(duration or 100)), self.advance_animation)

    def advance_animation(self):
        self.animation_job = None
        source = self.animation_source
        if source is None:
            return
        try:
            index = source.tell() + 1
            if index >= source.n_frames:
                self.animation_repeats += 1
                if self.animation_loop_limit and self.animation_repeats >= self.animation_loop_limit:
                    return
                index = self.animation_first_frame
            source.seek(index)
            self.image = ImageOps.exif_transpose(source).convert("RGBA")
            if self.rotation:
                self.image = self.image.rotate(self.rotation, expand=True)
            self.render()
            self.schedule_animation_frame()
        except (OSError, ValueError, EOFError) as error:
            self.stop_animation()
            messagebox.showerror("Could not play animation", str(error), parent=self)

    def navigate(self, delta):
        if not self.path or not self.paths:
            return
        index = self.paths.index(self.path)
        self.open_path(self.paths[(index + delta) % len(self.paths)])

    def toggle_fit(self):
        self.fit = not self.fit
        self.scale = 1.0
        self.offset = [0.0, 0.0]
        self.render()

    def zoom(self, event):
        if self.image is None:
            return
        old_scale = self.scale
        new_scale = min(32, max(.01, old_scale * (1.2 ** (event.delta / 120))))
        center_x = self.canvas.winfo_width() / 2
        center_y = self.canvas.winfo_height() / 2
        ratio = new_scale / old_scale
        self.offset[0] = event.x - center_x - (event.x - center_x - self.offset[0]) * ratio
        self.offset[1] = event.y - center_y - (event.y - center_y - self.offset[1]) * ratio
        self.scale, self.fit = new_scale, False
        self.render()

    def start_pan(self, event):
        self.drag = (event.x, event.y)

    def pan(self, event):
        if self.drag and self.image is not None:
            self.offset[0] += event.x - self.drag[0]
            self.offset[1] += event.y - self.drag[1]
            self.drag = (event.x, event.y)
            self.fit = False
            self.render()

    def render(self):
        self.rendered_region = None
        if self.image is None:
            self.canvas.delete("all")
            self.draw_navigation()
            return
        width, height = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        iw, ih = self.image.size
        if self.fit:
            self.scale = min(width / iw, height / ih)
        # Sample only the visible region so high zoom levels do not allocate huge images.
        left = width / 2 + self.offset[0] - iw * self.scale / 2
        top = height / 2 + self.offset[1] - ih * self.scale / 2
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(width, left + iw * self.scale), min(height, top + ih * self.scale)
        self.canvas.delete("all")
        if x1 > x0 and y1 > y0:
            box = ((x0-left)/self.scale, (y0-top)/self.scale, (x1-left)/self.scale, (y1-top)/self.scale)
            visible = self.image.resize((max(1, round(x1-x0)), max(1, round(y1-y0))), Image.Resampling.LANCZOS, box=box)
            checker = Image.new("RGBA", visible.size, "#40444b")
            checker.alpha_composite(visible)
            self.photo = ImageTk.PhotoImage(checker)
            self.canvas.create_image(x0, y0, image=self.photo, anchor="nw")
            self.rendered_region = (round(x0), round(y0), checker)
        self.draw_navigation()

    def over_navigation(self, x, y):
        if self.overlay_bounds is None:
            return False
        left, top, right, bottom = self.overlay_bounds
        return left <= x <= right and top <= y <= bottom

    def navigation_hit(self, x, y):
        for index, (left, top, right, bottom) in enumerate(self.overlay_hits):
            if left <= x <= right and top <= y <= bottom:
                return index
        return -1

    def show_navigation(self, event=None):
        if self.slideshow_active:
            return
        if event is not None and event.y < self.canvas.winfo_height() - self.navigation_reveal_height:
            if self.overlay_hover != -1:
                self.overlay_hover = -1
                self.draw_navigation()
            return
        if self.overlay_slide_job:
            self.after_cancel(self.overlay_slide_job)
            self.overlay_slide_job = None
        was_hidden = self.overlay_offset != 0
        self.overlay_offset = 0
        hover = self.navigation_hit(event.x, event.y) if event else -1
        if was_hidden or hover != self.overlay_hover or event is None:
            self.overlay_hover = hover
            self.draw_navigation()
        if self.overlay_hide_job:
            self.after_cancel(self.overlay_hide_job)
        self.overlay_hide_job = self.after(self.settings.get("pill_hide_seconds", 3) * 1000, self.hide_navigation)

    def hide_navigation(self):
        self.overlay_hide_job = None
        x, y = self.winfo_pointerxy()
        if self.over_navigation(x-self.canvas.winfo_rootx(), y-self.canvas.winfo_rooty()):
            self.overlay_hide_job = self.after(1000, self.hide_navigation)
            return
        self.overlay_hover = -1
        self.slide_navigation()

    def slide_navigation(self):
        self.overlay_slide_job = None
        self.overlay_offset = min(110, self.overlay_offset + 8)
        self.draw_navigation()
        if self.overlay_offset < 110:
            self.overlay_slide_job = self.after(16, self.slide_navigation)

    def draw_navigation(self):
        self.canvas.delete("navigation")
        self.overlay_bounds = None
        self.overlay_hits = []
        if self.slideshow_active or self.overlay_offset >= 110:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 24 or height < 24:
            return
        pill_scale = self.settings.get("pill_size", 100) / 100
        button_scale = pill_scale * self.settings.get("pill_button_size", 100) / 100
        pill_width = max(520*pill_scale, 488*button_scale + 32*pill_scale)
        pill_height = max(84*pill_scale, 60*button_scale + 24*pill_scale)
        fit = min(1, max(1, width-24)/pill_width)
        button_scale *= fit
        pill_scale *= fit
        pill_width, pill_height = round(pill_width*fit), round(pill_height*fit)
        margin = max(8, round(18*pill_scale))
        self.navigation_reveal_height = max(120, pill_height+margin+18)
        left = (width-pill_width)//2
        top = height-pill_height-margin+round(self.overlay_offset/110*(pill_height+margin+2))
        # Sample the displayed image itself, so the glass updates with pan, zoom and animation.
        glass = Image.new("RGBA", (pill_width, pill_height), BG)
        if self.rendered_region:
            rx, ry, pixels = self.rendered_region
            x0, y0 = max(left, rx), max(top, ry)
            x1, y1 = min(left+pill_width, rx+pixels.width), min(top+pill_height, ry+pixels.height)
            if x1 > x0 and y1 > y0:
                glass.paste(pixels.crop((x0-rx, y0-ry, x1-rx, y1-ry)), (x0-left, y0-top))
        glass = glass.filter(ImageFilter.GaussianBlur(self.settings.get("pill_blur", 20)))
        darkness = self.settings.get("pill_darkness", 71)
        tint = (5, 7, 10, round(darkness * 255 / 100))
        glass = Image.alpha_composite(glass, Image.new("RGBA", glass.size, tint))
        mask = Image.new("L", glass.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, pill_width-1, pill_height-1), radius=pill_height//2, fill=255)
        glass.putalpha(mask)
        slots = [round((72 if button == self.play_button else 52)*button_scale) for button in self.toolbar_buttons]
        x = (pill_width-sum(slots))//2
        for index, button in enumerate(self.toolbar_buttons):
            slot = slots[index]
            self.overlay_hits.append((left+x, top+4, left+x+slot, top+pill_height-4))
            name = button.icon_name
            if button == self.play_button:
                name = "pause" if self.slideshow_active and not self.slideshow_paused else "play"
            icon = self.icon_art[name]
            if (self.dark_mode.get() or darkness >= 45) and name in ("zoom_out", "zoom_in", "fit", "rotate_left", "rotate_right"):
                strokes = Image.new("RGBA", icon.size, "#c5cbd4")
                strokes.putalpha(icon.getchannel("A"))
                icon = strokes
            if str(button.cget("state")) == "disabled":
                icon = icon.copy()
                icon.putalpha(icon.getchannel("A").point(lambda alpha: alpha//3))
            elif index == self.overlay_hover:
                icon = ImageEnhance.Brightness(icon).enhance(0.85)
            icon = icon.resize((max(1, round(icon.width*button_scale)), max(1, round(icon.height*button_scale))), Image.Resampling.LANCZOS)
            glass.alpha_composite(icon, (x+(slot-icon.width)//2, (pill_height-icon.height)//2))
            x += slot
        self.navigation_photo = ImageTk.PhotoImage(glass, master=self)
        self.canvas.create_image(left, top, image=self.navigation_photo, anchor="nw", tags="navigation")
        self.overlay_bounds = (left, top, left+pill_width, top+pill_height)
        if self.overlay_hover is not None and 0 <= self.overlay_hover < len(self.toolbar_buttons):
            label = self.toolbar_buttons[self.overlay_hover].tooltip_label
            item = self.canvas.create_text(width//2, top-16, text=label,
                                            fill="#e5edf7", font=("Segoe UI", 9), tags="navigation")
            bounds = self.canvas.bbox(item)
            rectangle = self.canvas.create_rectangle(bounds[0]-7, bounds[1]-3, bounds[2]+7, bounds[3]+3,
                                                       fill="#252b35", outline="", tags="navigation")
            self.canvas.tag_raise(item, rectangle)

    def open_converter(self):
        if self.converter is None or not self.converter.winfo_exists():
            self.converter = Converter(self)
        self.converter.lift()

    def open_pill_settings(self):
        if self.pill_settings_window and self.pill_settings_window.winfo_exists():
            self.pill_settings_window.lift()
            return
        window = tk.Toplevel(self)
        self.pill_settings_window = window
        window.title("Navigation pill settings")
        window.transient(self)
        window.resizable(False, False)
        content = ttk.Frame(window, padding=18)
        content.pack(fill="both", expand=True)
        self.pill_controls = {}
        for row, (name, label, minimum, maximum, default) in enumerate(PILL_SETTINGS):
            ttk.Label(content, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=10)
            value = tk.IntVar(value=self.settings.get(name, default))
            number = ttk.Label(content, text=str(value.get()), width=4)
            number.grid(row=row, column=2, padx=(10, 0))

            def change(raw, key=name, variable=value, output=number):
                setting = round(float(raw))
                variable.set(setting)
                output.configure(text=str(setting))
                self.save_setting(key, setting)
                self.show_navigation()

            slider = ttk.Scale(content, from_=minimum, to=maximum, variable=value, command=change, length=240)
            slider.grid(row=row, column=1)
            self.pill_controls[name] = slider
        ttk.Label(content, text="Changes preview immediately and save automatically.").grid(
            row=len(PILL_SETTINGS), column=0, columnspan=3, sticky="w", pady=(6, 12))
        ttk.Button(content, text="Close", command=window.destroy).grid(row=len(PILL_SETTINGS)+1, column=2, sticky="e")
        ttk.Separator(content).grid(row=len(PILL_SETTINGS)+2, column=0, columnspan=3,
                                    sticky="ew", pady=(16, 10))
        ttk.Label(content, text=f"Created by Brian Westgate · Version {APP_VERSION}").grid(
            row=len(PILL_SETTINGS)+3, column=0, columnspan=2, sticky="w")
        self.github_link = ttk.Label(content, text="GitHub", cursor="hand2", takefocus=True,
                                     font=("Segoe UI", 9, "underline"))
        self.github_link.grid(row=len(PILL_SETTINGS)+3, column=2, sticky="e")
        self.github_link.bind("<Button-1>", lambda _: webbrowser.open(GITHUB_URL))
        self.github_link.bind("<Return>", lambda _: webbrowser.open(GITHUB_URL))
        self.apply_theme()
        self.show_navigation()

    def register_associations(self):
        executable = (Path(sys.executable) if getattr(sys, "frozen", False)
                      else Path(__file__).resolve().parent / "dist" / "AQUILINE.exe")
        try:
            register_windows_app(executable)
            os.startfile("ms-settings:defaultapps?registeredAppUser=AQUILINE")
        except OSError as error:
            messagebox.showerror("File associations", str(error), parent=self)


if __name__ == "__main__":
    Viewer().mainloop()
