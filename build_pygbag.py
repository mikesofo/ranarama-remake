#!/usr/bin/env python3
"""Stage and build a Pygbag (WebAssembly) distribution of ranarama-remake."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGE_DIR = ROOT / "pygbag-build"

INCLUDE_DIRS = ("src", "assets", "data")
INCLUDE_FILES = ("pyproject.toml",)


def inject_import(src: str, import_stmt: str) -> str:
    """Insert an import after module docstrings, comments, and __future__ imports."""
    if import_stmt in src:
        return src
    lines = src.splitlines(keepends=True)
    insert_idx = 0
    in_docstring = False
    doc_delim = ""

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if in_docstring:
            if stripped.endswith(doc_delim):
                in_docstring = False
                insert_idx = idx + 1
            continue
        if not stripped or stripped.startswith("#"):
            insert_idx = idx + 1
            continue
        if stripped.startswith(('"""', "'''")):
            doc_delim = stripped[:3]
            if len(stripped) >= 6 and stripped.endswith(doc_delim):
                insert_idx = idx + 1
            else:
                in_docstring = True
            continue
        if stripped.startswith("from __future__ import"):
            insert_idx = idx + 1
            continue
        break

    lines.insert(insert_idx, import_stmt + "\n")
    return "".join(lines)


def find_python_bin() -> str:
    """Prefer a project venv that has pygbag installed, otherwise fall back to sys.executable."""
    for venv_name in (".build-venv", ".venv"):
        candidate = ROOT / venv_name / "bin" / "python"
        if candidate.exists():
            check = subprocess.run(
                [str(candidate), "-c", "import pygbag"],
                capture_output=True,
            )
            if check.returncode == 0:
                return str(candidate)
    return sys.executable


def copy_project_tree() -> None:
    web_cache_backup: Path | None = None
    existing_cache = STAGE_DIR / "build" / "web-cache"
    if existing_cache.exists():
        web_cache_backup = ROOT / ".pygbag-web-cache-tmp"
        if web_cache_backup.exists():
            shutil.rmtree(web_cache_backup)
        shutil.move(str(existing_cache), str(web_cache_backup))

    if STAGE_DIR.exists():
        def _force_writable(func, path, exc_info):
            Path(path).chmod(0o700)
            func(path)
        shutil.rmtree(STAGE_DIR, onexc=_force_writable)
    STAGE_DIR.mkdir(parents=True)

    if web_cache_backup and web_cache_backup.exists():
        (STAGE_DIR / "build").mkdir(parents=True, exist_ok=True)
        shutil.move(str(web_cache_backup), str(existing_cache))

    for dir_name in INCLUDE_DIRS:
        src_dir = ROOT / dir_name
        if src_dir.is_dir():
            shutil.copytree(
                src_dir,
                STAGE_DIR / dir_name,
                ignore=shutil.ignore_patterns("__pycache__", "soundfonts", "*.pyc", "*.pyo"),
            )

    for file_name in INCLUDE_FILES:
        src_file = ROOT / file_name
        if src_file.is_file():
            shutil.copy2(src_file, STAGE_DIR / file_name)

    print("[ok] Staged src/, assets/, data/, and pyproject.toml into pygbag-build/", flush=True)


def swap_pygbag_audio() -> None:
    render_dir = STAGE_DIR / "src" / "render"
    pygbag_sfx = render_dir / "sound_fx-pygbag.py"
    target_sfx = render_dir / "sound_fx.py"
    if not pygbag_sfx.exists():
        print("[warn] src/render/sound_fx-pygbag.py not found; keeping sound_fx.py", flush=True)
        return

    src = pygbag_sfx.read_text(encoding="utf-8")

    old_start = """        try:
            sound = self._track_sound(self._current_track)
            if sound is None:
                return
            channel.set_volume(self.music_volume)
            channel.play(sound, loops=-1)
        except pygame.error:
            self._enabled = False
            self._playing = None
            return
        self._playing = sound"""

    new_start = """        try:
            ogg_name = f"{self._suite}-{self._style}-{self._current_track}.ogg"
            candidates = [
                Path(__file__).resolve().parents[2] / "assets" / "audio" / ogg_name,
                ASSETS_AUDIO_DIR / ogg_name,
                Path("assets/audio") / ogg_name,
            ]
            candidates.extend(Path("/data/data").glob(f"*/assets/assets/audio/{ogg_name}"))
            ogg = next((c for c in candidates if c.exists()), None)
            if ogg is not None:
                sound = pygame.mixer.Sound(file=str(ogg))
                channel.set_volume(self.music_volume)
                channel.play(sound, loops=-1)
                self._playing = sound
                print(f"[audio] playing {ogg}", flush=True)
                return
            print(f"[audio] missing {ogg_name}; searched {candidates}", flush=True)
            sound = self._track_sound(self._current_track)
            if sound is None:
                return
            channel.set_volume(self.music_volume)
            channel.play(sound, loops=-1)
        except Exception as exc:
            print(f"[audio] music play error: {exc}", flush=True)
            self._playing = None
            return
        self._playing = sound"""

    old_sfx = """            sound.set_volume(self.sfx_volume)
            sound.play()"""
    new_sfx = """            sound.set_volume(self.sfx_volume)
            sound.play()
            if self._current_track is not None and not self.muted and not self.music_channel_busy:
                self._start_current()"""

    assert old_start in src, "Could not find _start_current block in sound_fx-pygbag.py"
    assert old_sfx in src, "Could not find play_sfx block in sound_fx-pygbag.py"
    src = src.replace(old_start, new_start, 1).replace(old_sfx, new_sfx, 1)

    target_sfx.write_text(src, encoding="utf-8")
    pygbag_sfx.unlink()
    print("[ok] Replaced src/render/sound_fx.py with OGG Sound-channel player", flush=True)


def patch_paths() -> None:
    paths_file = STAGE_DIR / "src" / "core" / "paths.py"
    if not paths_file.exists():
        print("[warn] src/core/paths.py not found; skipping paths patch", flush=True)
        return

    src = paths_file.read_text(encoding="utf-8")
    if "emscripten" in src:
        print("[ok] src/core/paths.py already handles emscripten", flush=True)
        return

    web_helper = '''
def _is_web() -> bool:
    return sys.platform == "emscripten"


def _web_storage_dir(subdir: str) -> Path:
    base = Path(__file__).resolve().parents[2] / ".web_storage" / subdir
    base.mkdir(parents=True, exist_ok=True)
    return base
'''

    src = inject_import(src, "import sys")
    src = re.sub(
        r"(from pathlib import Path\n)",
        r"\1" + web_helper + "\n",
        src,
        count=1,
    )
    src = re.sub(
        r"(def\s+\w*(?:save|user|config|state|score)\w*\s*\([^)]*\)\s*->\s*Path:\n)",
        r'\1    if _is_web():\n        return _web_storage_dir("saves")\n',
        src,
    )
    src = re.sub(
        r"(def cache_home\([^)]*\) -> Path:\n)",
        r'\1    if _is_web():\n        return _web_storage_dir("cache")\n',
        src,
    )

    paths_file.write_text(src, encoding="utf-8")
    print("[ok] Patched src/core/paths.py for Emscripten local storage", flush=True)


def patch_game_app() -> None:
    app_file = STAGE_DIR / "src" / "render" / "game_app.py"
    if not app_file.exists():
        raise FileNotFoundError(f"Missing {app_file}")

    src = app_file.read_text(encoding="utf-8")
    src = inject_import(src, "import asyncio")
    src = inject_import(src, "import sys")

    run_pattern = re.compile(
        r"    def run\(self\) -> None:\n"
        r"        while self\.running:\n"
        r"(?P<body>(?:            .*\n)+?)"
        r"        pygame\.quit\(\)\n"
    )

    def _replace_run(match: re.Match[str]) -> str:
        body = match.group("body")
        if "asyncio.sleep" not in body:
            body += "            await asyncio.sleep(0)\n"
        return (
            "    async def run(self) -> None:\n"
            "        while self.running:\n"
            f"{body}"
            "        if sys.platform != \"emscripten\":\n"
            "            pygame.quit()\n"
        )

    src, count = run_pattern.subn(_replace_run, src, count=1)
    if count == 0:
        raise RuntimeError("Could not locate `def run(self) -> None:` loop in game_app.py")

    main_pattern = re.compile(
        r"def main\(\) -> None:\n"
        r"    GameApp\(\)\.run\(\)\n\n\n"
        r"if __name__ == \"__main__\":\n"
        r"    main\(\)\n"
    )
    src = main_pattern.sub(
        "async def main() -> None:\n"
        "    await GameApp().run()\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    asyncio.run(main())\n",
        src,
        count=1,
    )

    src = src.replace(
        "self._preload_thread.start()",
        "None if sys.platform == \"emscripten\" else self._preload_thread.start()",
    )
    src = src.replace(
        "self.screen = pygame.display.set_mode((LOGICAL_W, LOGICAL_H), flags)",
        "self.screen = pygame.display.set_mode((LOGICAL_W * 2, LOGICAL_H * 2) if sys.platform == \"emscripten\" else (LOGICAL_W, LOGICAL_H), pygame.SCALED if sys.platform == \"emscripten\" else flags)",
    )
    app_file.write_text(src, encoding="utf-8")
    print("[ok] Converted GameApp.run() and main() to async in src/render/game_app.py", flush=True)


def write_wave_shim() -> None:
    """Provide a minimal pure-Python wave module for Pygbag's stripped stdlib."""
    wave_file = STAGE_DIR / "wave.py"
    wave_code = '''"""Minimal pure-Python wave module shim for Emscripten/Pygbag."""
import struct

class Error(Exception):
    pass

class _WaveRead:
    def __init__(self, f):
        self._own = isinstance(f, (str, bytes))
        self._file = open(f, "rb") if self._own else f
        try:
            data = self._file.read()
            if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
                raise Error("Not a valid RIFF/WAVE file")
            pos = 12
            fmt_found = False
            self._nchannels = 1
            self._sampwidth = 2
            self._framerate = 44100
            self._frames = b""
            while pos + 8 <= len(data):
                chunk_id = data[pos:pos + 4]
                chunk_size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
                chunk_data = data[pos + 8:pos + 8 + chunk_size]
                if chunk_id == b"fmt " and len(chunk_data) >= 16:
                    audio_fmt, self._nchannels, self._framerate, _, _, bits = struct.unpack(
                        "<HHIIHH", chunk_data[:16]
                    )
                    if audio_fmt != 1:
                        raise Error("Unsupported compressed WAV format")
                    self._sampwidth = bits // 8
                    fmt_found = True
                elif chunk_id == b"data":
                    self._frames = chunk_data
                pos += 8 + chunk_size + (chunk_size & 1)
            if not fmt_found:
                raise Error("Missing fmt chunk")
        except Exception:
            if self._own and self._file:
                self._file.close()
            raise

    def getnchannels(self): return self._nchannels
    def getsampwidth(self): return self._sampwidth
    def getframerate(self): return self._framerate
    def getnframes(self):
        frame_bytes = max(1, self._nchannels * self._sampwidth)
        return len(self._frames) // frame_bytes
    def getparams(self):
        return (self._nchannels, self._sampwidth, self._framerate, self.getnframes(), "NONE", "not compressed")
    def readframes(self, n):
        frame_bytes = max(1, self._nchannels * self._sampwidth)
        return self._frames[:n * frame_bytes]
    def close(self):
        if self._own and self._file:
            self._file.close()
            self._file = None
    def __enter__(self): return self
    def __exit__(self, *args): self.close()

class _WaveWrite:
    def __init__(self, f):
        self._own = isinstance(f, (str, bytes))
        self._file = open(f, "wb") if self._own else f
        self._nchannels = 1
        self._sampwidth = 2
        self._framerate = 44100
        self._nframes = 0
        self._frames = bytearray()

    def setnchannels(self, n): self._nchannels = n
    def getsampwidth(self): return self._sampwidth
    def setsampwidth(self, s): self._sampwidth = s
    def setframerate(self, r): self._framerate = int(r)
    def setnframes(self, n): self._nframes = n
    def setparams(self, params):
        self._nchannels, self._sampwidth, self._framerate, self._nframes = params[:4]

    def writeframesraw(self, data):
        self._frames.extend(data)

    def writeframes(self, data):
        self.writeframesraw(data)

    def close(self):
        if self._file is None:
            return
        data_size = len(self._frames)
        byte_rate = self._framerate * self._nchannels * self._sampwidth
        block_align = self._nchannels * self._sampwidth
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + data_size, b"WAVE",
            b"fmt ", 16, 1, self._nchannels, self._framerate,
            byte_rate, block_align, self._sampwidth * 8,
            b"data", data_size,
        )
        self._file.write(header)
        self._file.write(self._frames)
        if self._own:
            self._file.close()
        self._file = None

    def __enter__(self): return self
    def __exit__(self, *args): self.close()

def open(f, mode=None):
    if mode in (None, "r", "rb"):
        return _WaveRead(f)
    if mode in ("w", "wb"):
        return _WaveWrite(f)
    raise Error(f"Unsupported wave mode: {mode}")
'''
    wave_file.write_text(wave_code, encoding="utf-8")
    print("[ok] Wrote pure-Python wave.py shim for Pygbag", flush=True)


def write_pygbag_main() -> None:
    """Ensure top-level main.py has an async main() entrypoint required by Pygbag."""
    main_file = STAGE_DIR / "main.py"
    main_code = '''"""Pygbag WebAssembly entry point for ranarama-remake."""

import asyncio
import sys
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if sys.platform == "emscripten":
    _orig_sysfont = pygame.font.SysFont
    def _web_sysfont(name, size, bold=False, italic=False):
        font_path = ROOT / "assets" / "fonts" / "mono.ttf"
        if font_path.exists():
            return pygame.font.Font(str(font_path), size)
        return _orig_sysfont(name, size, bold=bold, italic=italic)
    pygame.font.SysFont = _web_sysfont

from src.render.game_app import GameApp


async def main() -> None:
    app = GameApp()
    await app.run()





if __name__ == "__main__":
    asyncio.run(main())
'''
    main_file.write_text(main_code, encoding="utf-8")
    print("[ok] Wrote async main.py entrypoint for Pygbag", flush=True)


def prewarm_audio_cache(py_bin: str) -> None:
    """Pre-generate synthesized PCM sound cache so browser startup does not stall."""
    script = (
        "import sys; sys.path.insert(0, '.'); "
        "import pygame; pygame.init(); "
        "from src.render import sound_fx; "
        "print('[ok] Audio module imported cleanly')"
    )
    res = subprocess.run(
        [py_bin, "-c", script],
        cwd=STAGE_DIR,
        capture_output=True,
        text=True,
    )
    if res.returncode == 0:
        print(res.stdout.strip(), flush=True)
    else:
        print(f"[warn] Audio prewarm skipped: {res.stderr.strip()}", flush=True)


def run_pygbag(py_bin: str, build_only: bool, port: int) -> None:
    cmd = [py_bin, "-u", "-m", "pygbag", "--cdn", "https://pygame-web.github.io/cdn/0.9.3/", "--port", str(port)]
    if build_only:
        cmd.append("--build")
    cmd.append(str(STAGE_DIR))
    print(f"[run] {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, stdin=subprocess.DEVNULL, check=True)



def patch_staged_sound_fx() -> None:
    sfx_file = BUILD_DIR / "src" / "render" / "sound_fx.py"
    if not sfx_file.exists():
        return
    src = sfx_file.read_text(encoding="utf-8")

    # 1. Load pre-encoded *-pygbag.ogg directly without manifest sha256 / nframes rejection
    old_loader = '    root = ASSETS_AUDIO_DIR if asset_dir is None else asset_dir'
    new_loader = """    root = ASSETS_AUDIO_DIR if asset_dir is None else asset_dir
    pygbag_ogg = root / f"{suite}-{style}-{track}-pygbag.ogg"
    if pygbag_ogg.exists() and pygame is not None and pygame.mixer.get_init():
        try:
            snd = pygame.mixer.Sound(file=str(pygbag_ogg))
            samples = array.array("h")
            samples.frombytes(snd.get_raw())
            info = pygame.mixer.get_init()
            if info and info[2] > 1:
                samples = samples[::info[2]]
            return samples
        except Exception:
            pass"""
    if old_loader in src and "pygbag_ogg" not in src:
        src = src.replace(old_loader, new_loader, 1)

    # 2. Always consult _load_track_asset even when _defer_missing_tracks is True
    old_defer = '            if samples is None and self._asset_dir is not None:'
    new_defer = '            if samples is None:'
    if old_defer in src:
        src = src.replace(old_defer, new_defer, 1)

    sfx_file.write_text(src, encoding="utf-8")
    print("[ok] Patched staged src/render/sound_fx.py to load *-pygbag.ogg directly")


def patch_web_index_html() -> None:
    """Lock 16:9 DPR-aware integer pixel scaling and fullscreen on click in index.html."""
    index_file = STAGE_DIR / "build" / "web" / "index.html"
    if not index_file.exists():
        print("[warn] build/web/index.html not found", flush=True)
        return

    html = index_file.read_text(encoding="utf-8")
    html = re.sub(r'fb_width\s*:\s*"\d+"', 'fb_width : "640"', html)
    html = re.sub(r'fb_height\s*:\s*"\d+"', 'fb_height : "360"', html)
    html = re.sub(
        r"canvas\.emscripten\s*\{[^}]*\}",
        """canvas.emscripten {
            border: 0px none;
            background-color: #000;
            padding: 0;
            margin: auto;
            position: absolute;
            top: 0;
            bottom: 0;
            left: 0;
            right: 0;
            z-index: 5;
            image-rendering: -moz-crisp-edges !important;
            image-rendering: crisp-edges !important;
            image-rendering: pixelated !important;
        }""",
        html,
        count=1,
    )
    html = html.replace("background-color:powderblue;", "background-color:#000;")

    dpr_script = """<script>
(function() {
    function patchGLNearest(proto) {
        if (!proto || !proto.texParameteri) return;
        const orig = proto.texParameteri;
        proto.texParameteri = function(target, pname, param) {
            if ((pname === 0x2800 || pname === 0x2801) && (param === 0x2601 || param === 0x2703)) {
                param = 0x2600; // GL_NEAREST
            }
            return orig.call(this, target, pname, param);
        };
    }
    if (window.WebGLRenderingContext) patchGLNearest(WebGLRenderingContext.prototype);
    if (window.WebGL2RenderingContext) patchGLNearest(WebGL2RenderingContext.prototype);
    function snapCanvasToPhysicalPixels() {
        const c = document.getElementById("canvas");
        if (!c) return;
        const dpr = window.devicePixelRatio || 1;
        const physW = Math.floor(window.innerWidth * dpr);
        const physH = Math.floor(window.innerHeight * dpr);
        const scale = Math.max(1, Math.min(Math.floor(physW / 640), Math.floor(physH / 360)));
        c.style.setProperty("width", ((640 * scale) / dpr) + "px", "important");
        c.style.setProperty("height", ((360 * scale) / dpr) + "px", "important");
        c.style.setProperty("image-rendering", "crisp-edges", "important");
    }
    function enterFullscreen() {
        const el = document.documentElement;
        if (!document.fullscreenElement && el.requestFullscreen) {
            el.requestFullscreen().catch(() => {});
        }
        setTimeout(snapCanvasToPhysicalPixels, 150);
    }
    window.addEventListener("resize", snapCanvasToPhysicalPixels);
    document.addEventListener("fullscreenchange", snapCanvasToPhysicalPixels);
    window.addEventListener("pointerdown", enterFullscreen, { once: true });
    window.addEventListener("keydown", (e) => {
        if (e.key === "F11" || (e.altKey && e.key === "Enter")) {
            e.preventDefault();
            if (document.fullscreenElement) {
                document.exitFullscreen().catch(() => {});
            } else {
                enterFullscreen();
            }
        }
    });
    setInterval(snapCanvasToPhysicalPixels, 200);
    snapCanvasToPhysicalPixels();
})();
</script>
</body>"""

    if "snapCanvasToPhysicalPixels" not in html:
        html = html.replace("</body>", dpr_script, 1)

    index_file.write_text(html, encoding="utf-8")
    print("[ok] Patched build/web/index.html with !important DPR integer scaling & fullscreen", flush=True)

def main() -> None:
    parser = argparse.ArgumentParser(description="Convert and build ranarama-remake with Pygbag.")
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="Only generate pygbag-build/ without running pygbag.",
    )
    parser.add_argument(
        "--build-only",
        action="store_true",
        help="Build static web bundle (pygbag-build/build/web) without starting dev server.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Local dev server port for pygbag (default: 8000).",
    )
    args = parser.parse_args()

    py_bin = find_python_bin()
    copy_project_tree()
    swap_pygbag_audio()
    patch_paths()
    patch_game_app()
    write_pygbag_main()
    write_wave_shim()
    prewarm_audio_cache(py_bin)

    if not args.stage_only:
        run_pygbag(py_bin=py_bin, build_only=args.build_only, port=args.port)
        patch_web_index_html()




def patch_web_index_html() -> None:
    """Lock 16:9 DPR-aware integer pixel scaling and fullscreen on click in index.html."""
    index_file = STAGE_DIR / "build" / "web" / "index.html"
    if not index_file.exists():
        print("[warn] build/web/index.html not found", flush=True)
        return

    html = index_file.read_text(encoding="utf-8")
    html = re.sub(
        r"canvas\.emscripten\s*\{[^}]*\}",
        """canvas.emscripten {
            border: 0px none;
            background-color: #000;
            padding: 0;
            margin: auto;
            position: absolute;
            top: 0;
            bottom: 0;
            left: 0;
            right: 0;
            z-index: 5;
            image-rendering: crisp-edges !important;
            image-rendering: pixelated !important;
        }""",
        html,
        count=1,
    )
    html = html.replace("background-color:powderblue;", "background-color:#000;")

    dpr_script = """<script>
(function() {
    function snapCanvasToPhysicalPixels() {
        const c = document.getElementById("canvas");
        if (!c) return;
        const dpr = window.devicePixelRatio || 1;
        const physW = Math.floor(window.innerWidth * dpr);
        const physH = Math.floor(window.innerHeight * dpr);
        const scale = Math.max(1, Math.min(Math.floor(physW / 640), Math.floor(physH / 360)));
        c.style.setProperty("width", ((640 * scale) / dpr) + "px", "important");
        c.style.setProperty("height", ((360 * scale) / dpr) + "px", "important");
        c.style.setProperty("image-rendering", "crisp-edges", "important");
    }
    function enterFullscreen() {
        const el = document.documentElement;
        if (!document.fullscreenElement && el.requestFullscreen) {
            el.requestFullscreen().catch(() => {});
        }
        setTimeout(snapCanvasToPhysicalPixels, 150);
    }
    window.addEventListener("resize", snapCanvasToPhysicalPixels);
    document.addEventListener("fullscreenchange", snapCanvasToPhysicalPixels);
    window.addEventListener("pointerdown", enterFullscreen, { once: true });
    window.addEventListener("keydown", (e) => {
        if (e.key === "F11" || (e.altKey && e.key === "Enter")) {
            e.preventDefault();
            if (document.fullscreenElement) {
                document.exitFullscreen().catch(() => {});
            } else {
                enterFullscreen();
            }
        }
    });
    setInterval(snapCanvasToPhysicalPixels, 200);
    snapCanvasToPhysicalPixels();
})();
</script>
</body>"""

    if "snapCanvasToPhysicalPixels" not in html:
        html = html.replace("</body>", dpr_script, 1)

    index_file.write_text(html, encoding="utf-8")
    print("[ok] Patched build/web/index.html with !important DPR integer scaling & fullscreen", flush=True)


if __name__ == "__main__":
    main()
