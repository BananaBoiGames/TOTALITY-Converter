import os
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

BG, CARD, LINE, MUTED = "#0f0f12", "#1c1c22", "#a5a5b0", "#8b8b96"
FONT = "YT2MP3 Condensed"
WIDTH, HEIGHT = 480, 580
TEMP_PREFIX = "totality-temp-"
HIDE_CONSOLE = 0x08000000 if os.name == "nt" else 0
FROZEN = getattr(sys, "frozen", False)
YELLOW, BLUE = "#F7ED8E", "#201FA6"
AUDIO = ["MP3", "OGG", "WAV", "FLAC"]
VIDEO_IN = "mp4 mov mkv webm avi wmv flv m4v".split()
AUDIO_IN = "mp3 ogg wav flac m4a aac wma opus".split()
IMAGE_IN = "png jpg jpeg webp bmp ico gif".split()
KINDS = {
    "video": (BLUE, "#fff", {"Video": ["MP4", "MOV", "MKV", "WEBM"], "Audio": AUDIO,
                            "GIF": ["GIF", "WEBP", "Frames"]}),
    "audio": (YELLOW, "#000", {"Audio": AUDIO}),
    "image": (YELLOW, "#000", {"Image": ["PNG", "JPG", "WEBP", "BMP", "ICO", "GIF"]}),
    "anim":  (BLUE, "#fff", {"Animation": ["GIF", "WEBP", "MP4", "WEBM", "Frames"]}),
}


def find_file(filename):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(base / filename)


FONT_PATH = find_file("Adult-Swim-Font.ttf")


def add_font():
    if os.name != "nt" or not os.path.exists(FONT_PATH):
        return
    try:
        import ctypes
        ctypes.windll.gdi32.AddFontResourceExW(FONT_PATH, 0x10, 0)
    except OSError:
        pass


def write_log(text):
    try:
        folder = Path(os.getenv("LOCALAPPDATA", Path.home())) / "TOTALITY"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "converter-log.txt"
        if path.exists() and path.stat().st_size > 200000:
            path.unlink()
        with open(path, "a", encoding="utf-8") as log:
            log.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text.strip() + "\n\n")
    except OSError:
        pass


def sweep_old_temp_folders(folder):
    try:
        for item in Path(folder).glob(TEMP_PREFIX + "*"):
            if item.is_dir() and time.time() - item.stat().st_mtime > 86400:
                shutil.rmtree(item, ignore_errors=True)
    except OSError:
        pass


def find_ffmpeg():
    local = find_file("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if os.path.exists(local):
        return local
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
    except ImportError:
        if FROZEN:
            return None
        subprocess.run([sys.executable, "-m", "pip", "install", "imageio-ffmpeg"], creationflags=HIDE_CONSOLE)
        try:
            import imageio_ffmpeg
        except ImportError:
            return None
    return imageio_ffmpeg.get_ffmpeg_exe()


def seconds(text):
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def need_pillow():
    try:
        import PIL
    except ImportError:
        if not FROZEN:
            subprocess.run([sys.executable, "-m", "pip", "install", "pillow"], creationflags=HIDE_CONSOLE)
    try:
        import PIL
        return True
    except ImportError:
        return False


def need_send2trash():
    try:
        import send2trash
    except ImportError:
        if not FROZEN:
            subprocess.run([sys.executable, "-m", "pip", "install", "send2trash"], creationflags=HIDE_CONSOLE)
    try:
        import send2trash
        return True
    except ImportError:
        return False


def make_window():
    try:
        import tkinterdnd2
    except ImportError:
        if not FROZEN:
            subprocess.run([sys.executable, "-m", "pip", "install", "tkinterdnd2"], creationflags=HIDE_CONSOLE)
    try:
        from tkinterdnd2 import TkinterDnD
        return TkinterDnD.Tk()
    except (ImportError, RuntimeError, tk.TclError):
        write_log(traceback.format_exc())
        return tk.Tk()


def type_of(path):
    return os.path.splitext(path)[1][1:].lower().replace("jpeg", "jpg")


def kind_of(path):
    ext = type_of(path)
    if ext in VIDEO_IN:
        return "video"
    if ext in AUDIO_IN:
        return "audio"
    if ext not in IMAGE_IN:
        return None
    if ext in ("gif", "webp"):
        from PIL import Image
        try:
            with Image.open(path) as im:
                return "anim" if getattr(im, "is_animated", False) else "image"
        except OSError:
            return None
    return "image"


def read_frames(im, stop_if_cancelled):
    from PIL import ImageSequence
    for f in ImageSequence.Iterator(im):
        stop_if_cancelled()
        rgba = f.convert("RGBA")
        yield rgba, f.info.get("duration") or 100


def on_white(pic):
    from PIL import Image
    white = Image.new("RGBA", pic.size, "white")
    white.alpha_composite(pic)
    return white.convert("RGB")


def image_convert(src, out, ext, stop_if_cancelled):
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        if getattr(im, "is_animated", False) and ext in ("gif", "webp"):
            frames, times = zip(*read_frames(im, stop_if_cancelled))
            frames[0].save(out, save_all=True, append_images=frames[1:], duration=list(times),
                           loop=0, disposal=2)
        elif ext == "frames":
            os.makedirs(out)
            for n, (f, _) in enumerate(read_frames(im, stop_if_cancelled), 1):
                f.save(os.path.join(out, f"{n:04d}.png"))
        else:
            pic = ImageOps.exif_transpose(im).convert("RGBA")
            if ext in ("jpg", "bmp"):
                pic = on_white(pic)
            if ext == "ico":
                pic.thumbnail((256, 256))
            pic.save(out, quality=95)


def webp_to_list(src, tmp, stop_if_cancelled):
    from PIL import Image
    lines = []
    with Image.open(src) as im:
        for n, (f, ms) in enumerate(read_frames(im, stop_if_cancelled)):
            on_white(f).save(os.path.join(tmp, f"{n:05d}.png"))
            lines += [f"file '{n:05d}.png'", f"duration {ms / 1000}"]
    listing = os.path.join(tmp, "list.txt")
    with open(listing, "w") as fh:
        fh.write("\n".join(lines + [lines[-2]]))
    return listing


def codec_args(ext, shrink):
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    h264 = ["-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-vf", even, "-c:a", "aac"]
    size = "fps=15,scale='min(480,iw)':-1:flags=lanczos," if shrink else ""
    return {
        "mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
        "ogg": ["-vn", "-c:a", "libvorbis", "-q:a", "5"],
        "wav": ["-vn", "-c:a", "pcm_s16le"],
        "flac": ["-vn", "-c:a", "flac"],
        "mp4": h264 + ["-movflags", "+faststart"],
        "mov": h264,
        "mkv": h264,
        "webm": ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-c:a", "libopus"],
        "gif": ["-vf", size + "split[a][b];[a]palettegen[p];[b][p]paletteuse", "-loop", "0"],
        "webp": ["-vf", size + "null", "-an", "-c:v", "libwebp", "-quality", "85", "-loop", "0"],
    }[ext]


class App:
    def __init__(self, root):
        self.root = root
        self.files, self.kind, self.group, self.extension = [], None, None, None
        downloads = Path.home() / "Downloads"
        self.folder = str(downloads if downloads.is_dir() else Path.home())
        self.proc, self.worker, self.is_busy = None, None, False
        self.recycle = False
        self.cancel_flag = threading.Event()
        self.message, self.color, self.done = "", MUTED, 0
        self.events = queue.Queue()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.gif_label, self.gifs, self.frame = None, {}, 0
        self.corner = random.choice([(0, 0), (1, 0), (0, 1), (1, 1)])
        self.setup_screen()

    def label(self, parent, text="", size=13, fg="#fff", bg=BG, **kw):
        return tk.Label(parent, text=text, font=(FONT, size), fg=fg, bg=bg, **kw)

    def button(self, text, x, y, w, h, cmd, bg=CARD, fg="#fff", size=13):
        b = self.label(self.page, text, size, fg, bg, highlightthickness=1,
                       highlightbackground=LINE, cursor="hand2")
        b.place(x=x, y=y, width=w, height=h)
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def setup_screen(self):
        self.page = tk.Frame(self.root, bg=BG)
        self.page.place(x=0, y=0, width=WIDTH, height=HEIGHT)
        self.label(self.page, "TOTALITY", 34).place(x=240, y=220, anchor="center")
        self.note = self.label(self.page, "Setting up...", fg=MUTED)
        self.note.place(x=240, y=270, anchor="center")
        bar = tk.Frame(self.page, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        bar.place(x=60, y=300, width=360, height=18)
        fill = tk.Frame(bar, bg=BLUE)
        result = {}
        worker = threading.Thread(target=lambda: result.update(pillow=need_pillow(), trash=need_send2trash(), path=find_ffmpeg()), daemon=True)
        worker.start()

        def tick(p=0.0):
            p = min(p + 0.04, 0.9) if worker.is_alive() else 1.0
            fill.place(x=0, y=0, relwidth=p, relheight=1)
            if worker.is_alive() or p < 1:
                return self.root.after(60, tick, p)
            self.ffmpeg = result.get("path")
            if not self.ffmpeg:
                return self.note.config(text="FFmpeg not found. Put it next to this app.", fg="#f55")
            if not result.get("pillow"):
                return self.note.config(text="Pillow not installed. Run: pip install pillow", fg="#f55")
            if not result.get("trash"):
                return self.note.config(text="send2trash not installed. Run: pip install send2trash", fg="#f55")
            self.root.after(300, self.main_screen)
        tick()

    def main_screen(self):
        self.page.destroy()
        self.page = tk.Frame(self.root, bg=BG)
        self.page.place(x=0, y=0, width=WIDTH, height=HEIGHT)
        self.load_gifs()
        try:
            self.root.drop_target_register("DND_Files")
            self.root.dnd_bind("<<Drop>>", self.drop_files)
        except (AttributeError, tk.TclError):
            write_log(traceback.format_exc())
        self.draw()
        self.poll()
        self.animate()

    def load_gifs(self):
        from PIL import Image, ImageTk
        for name in ("piz1", "piz2"):
            self.gifs[name] = []
            try:
                with Image.open(find_file(name + ".gif")) as im:
                    frames = list(read_frames(im, lambda: None))
                boxes = [f.getbbox() for f, _ in frames if f.getbbox()]
                if boxes:
                    left, top, right, bottom = zip(*boxes)
                    area = (min(left), min(top), max(right), max(bottom))
                    self.gifs[name] = [(ImageTk.PhotoImage(f.crop(area)), max(ms, 20)) for f, ms in frames]
            except OSError:
                pass

    def animate(self):
        frames = self.gifs["piz2" if self.is_busy else "piz1"]
        delay = 100
        if frames:
            self.frame = (self.frame + 1) % len(frames)
            image, delay = frames[self.frame]
            self.gif_label.config(image=image)
        self.root.after(delay, self.animate)

    def draw(self):
        for w in self.page.winfo_children():
            w.destroy()
        self.label(self.page, "TOTALITY", 14, MUTED).place(x=240, y=30, anchor="center")
        self.label(self.page, "CONVERTER", 36).place(x=240, y=68, anchor="center")

        if not self.files:
            hint = "Drag files here or click to choose"
        elif len(self.files) == 1:
            hint = os.path.basename(self.files[0])[:44]
        else:
            hint = f"{len(self.files)} files selected"
        self.button(hint, 40, 110, 400, 80, self.pick_files, fg="#fff" if self.files else MUTED)

        if self.files:
            groups = KINDS[self.kind][2]
            if len(groups) > 1:
                for i, name in enumerate(groups):
                    on = name == self.group
                    self.button(name, 90 + i * 100, 208, 100, 32, lambda n=name: self.pick_mode(n),
                                BLUE if on else CARD, "#fff")
            options = self.options(self.group)
            width = min(100, 400 // len(options))
            left = 240 - width * len(options) // 2
            for i, name in enumerate(options):
                on = name == self.extension
                self.button(name, left + i * width, 254, width, 36, lambda n=name: self.pick_type(n),
                            BLUE if on else CARD, "#fff", 12)
            self.button("Cancel" if self.is_busy else "Convert", 40, 312, 360, 48,
                        self.cancel_convert if self.is_busy else self.start_convert, YELLOW, "#000", 18)
            self.draw_switch(410, 312)

        path = self.folder if len(self.folder) <= 36 else "..." + self.folder[-33:]
        self.label(self.page, "Saving to " + path, 11, MUTED).place(x=240, y=392, anchor="center")
        self.button("change folder", 185, 406, 110, 24, self.choose_folder, fg=MUTED, size=11)

        self.fill = None
        if self.is_busy or self.done:
            bar = tk.Frame(self.page, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            bar.place(x=40, y=448, width=400, height=18)
            self.fill = tk.Frame(bar, bg=BLUE)
            self.fill.place(x=0, y=0, relwidth=self.done, relheight=1)
        self.label(self.page, self.message, 12, self.color, wraplength=290).place(x=240, y=478, anchor="n")

        cx, cy = self.corner
        self.gif_label = tk.Label(self.page, bg=BG, bd=0)
        self.gif_label.place(x=4 + cx * 472, y=4 + cy * 572, anchor=("s" if cy else "n") + ("e" if cx else "w"))
        frames = self.gifs.get("piz2" if self.is_busy else "piz1")
        if frames:
            self.gif_label.config(image=frames[self.frame % len(frames)][0])

    def draw_switch(self, x, y):
        switch = tk.Canvas(self.page, width=30, height=48, bg=CARD, bd=0, cursor="hand2",
                           highlightthickness=0)
        switch.place(x=x, y=y)
        switch.create_rectangle(0, 0, 29, 47, outline=LINE)
        top = 4 if self.recycle else 25
        switch.create_rectangle(5, top, 25, top + 19, width=0, fill=YELLOW if self.recycle else MUTED)
        switch.bind("<Button-1>", lambda e: self.flip_switch())
        self.label(self.page, "recycle", 10, YELLOW if self.recycle else MUTED).place(
            x=x + 15, y=y + 60, anchor="center")

    def flip_switch(self):
        if not self.is_busy:
            self.recycle = not self.recycle
            self.reset("Originals will go to the Recycle Bin." if self.recycle else "")

    def options(self, group):
        types = {type_of(f) for f in self.files}
        same = types.pop().upper() if len(types) == 1 else None
        return [o for o in KINDS[self.kind][2][group] if o != same]

    def reset(self, message="", color=MUTED):
        self.message, self.color, self.done = message, color, 0
        self.draw()

    def pick_mode(self, group):
        if not self.is_busy:
            self.group, self.extension = group, self.options(group)[0]
            self.reset()

    def pick_type(self, fmt):
        if not self.is_busy:
            self.extension = fmt
            self.reset()

    def pick_files(self):
        if self.is_busy:
            return
        every = " ".join("*." + x for x in VIDEO_IN + AUDIO_IN + IMAGE_IN)
        files = list(filedialog.askopenfilenames(filetypes=[("Media files", every)]))
        self.add_files(files)

    def drop_files(self, event):
        self.add_files(list(self.root.tk.splitlist(event.data)))
        return event.action

    def add_files(self, files):
        if self.is_busy:
            return
        if not files:
            return
        kinds = {kind_of(f) for f in files}
        if None in kinds:
            return self.reset("One of those files isn't supported or is damaged.", "#f55")
        if len(kinds) > 1:
            return self.reset("Pick files of one type at a time.", "#f55")
        self.files, self.kind = files, kinds.pop()
        self.pick_mode(next(iter(KINDS[self.kind][2])))

    def choose_folder(self):
        if not self.is_busy:
            self.folder = filedialog.askdirectory(initialdir=self.folder) or self.folder
            self.draw()

    def start_convert(self):
        self.is_busy = True
        self.cancel_flag.clear()
        self.reset("Converting...")
        self.worker = threading.Thread(target=self.work, daemon=True,
                                       args=(list(self.files), self.extension, self.folder, self.recycle))
        self.worker.start()

    def cancel_convert(self):
        self.cancel_flag.set()
        if self.proc:
            self.proc.kill()

    def close(self):
        self.cancel_convert()
        if self.worker:
            self.worker.join(10)
        self.root.destroy()

    def stop_if_cancelled(self):
        if self.cancel_flag.is_set():
            raise RuntimeError("Cancelled.")

    def output_path(self, src, ext, folder):
        stem = os.path.splitext(os.path.basename(src))[0]
        end = "_frames" if ext == "frames" else "." + ext
        path, n = os.path.join(folder, stem + end), 1
        while os.path.exists(path):
            path, n = os.path.join(folder, f"{stem} ({n}){end}"), n + 1
        return path

    def work(self, files, fmt, folder, recycle):
        saved, failed = 0, []
        sweep_old_temp_folders(folder)
        for i, src in enumerate(files):
            try:
                self.stop_if_cancelled()
                os.makedirs(folder, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX, dir=folder) as tmp:
                    ext = fmt.lower()
                    temp = os.path.join(tmp, "frames" if ext == "frames" else "out." + ext)
                    self.convert(src, temp, ext, tmp, i, len(files))
                    self.stop_if_cancelled()
                    os.replace(temp, self.output_path(src, ext, folder))
                saved += 1
                if recycle:
                    self.move_to_bin(src, failed)
            except Exception as e:
                if self.cancel_flag.is_set():
                    break
                write_log(traceback.format_exc())
                failed.append(f"{os.path.basename(src)[:24]}: {str(e)[-60:]}")
            self.events.put(("progress", (i + 1) / len(files)))
        text = f"Saved {saved} of {len(files)} file(s)."
        if self.cancel_flag.is_set():
            text = "Cancelled. " + text
        elif failed:
            text += "\n" + "\n".join(failed[:2])
        self.events.put(("end", (text, "#f55" if failed or self.cancel_flag.is_set() else "#4ade80", saved / len(files))))

    def move_to_bin(self, src, failed):
        try:
            from send2trash import send2trash
            send2trash(os.path.normpath(src))
        except Exception:
            write_log(traceback.format_exc())
            failed.append(f"{os.path.basename(src)[:24]}: converted, but the original stayed.")

    def convert(self, src, out, ext, tmp, index, count):
        kind = kind_of(src)
        if kind is None:
            raise RuntimeError("File is missing or damaged.")
        if kind == "image" or (kind == "anim" and ext in ("gif", "webp", "frames")):
            return image_convert(src, out, ext, self.stop_if_cancelled)
        source = ["-i", src]
        if kind == "anim" and type_of(src) == "webp":
            source = ["-f", "concat", "-safe", "0", "-i", webp_to_list(src, tmp, self.stop_if_cancelled)]
        info = subprocess.run([self.ffmpeg, "-hide_banner", *source], capture_output=True, text=True,
                              errors="replace", creationflags=HIDE_CONSOLE).stderr
        if "Stream #" not in info:
            raise RuntimeError("File is damaged or unreadable.")
        if ext.upper() in AUDIO and "Audio:" not in info:
            raise RuntimeError("This file has no sound.")
        if ext == "frames":
            os.makedirs(out)
            out = os.path.join(out.replace("%", "%%"), "%04d.png")
            args = []
        else:
            args = codec_args(ext, shrink=kind == "video")
        if ext in ("mp4", "mov", "mkv") and kind == "video":
            maps = ["-map", "0:V:0", "-map", "0:a?"]
            subs = re.findall(r"Subtitle: (\w+)", info)
            if subs and all(x in ("subrip", "ass", "ssa", "mov_text", "webvtt") for x in subs):
                maps += ["-map", "0:s?", "-c:s", "srt" if ext == "mkv" else "mov_text"]
            sound = re.findall(r"Audio: (\w+)", info)
            if re.search(r"Video: h264.*yuv420p", info) and all(a in ("aac", "mp3") for a in sound):
                args = ["-c:v", "copy", "-c:a", "copy"]
            args = maps + args
        self.run([self.ffmpeg, "-y", "-nostdin", *source, *args, "-progress", "pipe:1", out],
                 index, count)

    def run(self, cmd, index, count):
        self.stop_if_cancelled()
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, errors="replace", creationflags=HIDE_CONSOLE)
        if self.cancel_flag.is_set():
            self.proc.kill()
        length, last = None, ""
        for line in self.proc.stdout:
            found = re.search(r"Duration: (\d+:\d+:[\d.]+)", line)
            if found:
                length = seconds(found[1])
            done = re.match(r"out_time=(\d+:\d+:[\d.]+)", line)
            if done and length:
                self.events.put(("progress", (index + min(seconds(done[1]) / length, 1)) / count))
            if "rror" in line or "Invalid" in line:
                last = line.strip()
        if self.proc.wait():
            raise RuntimeError(last or "Conversion failed.")

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "progress":
                self.done = value
                if self.fill:
                    self.fill.place(x=0, y=0, relwidth=value, relheight=1)
            else:
                self.is_busy = False
                self.message, self.color, self.done = value
                self.files = [f for f in self.files if os.path.exists(f)]
                self.draw()
        self.root.after(100, self.poll)


def main():
    root = make_window()
    root.title("TOTALITY CONVERTER")
    root.configure(bg=BG)
    x = (root.winfo_screenwidth() - WIDTH) // 2
    y = (root.winfo_screenheight() - HEIGHT) // 2
    root.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")
    root.resizable(False, False)
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TOTALITY.Converter")
            root.iconbitmap(default=find_file("icon.ico"))
    except (OSError, tk.TclError):
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    add_font()
    main()
