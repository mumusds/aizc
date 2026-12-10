"""D09 (R060, T060): a video is kept as its link, title and description; no code path downloads it, extracts its
audio or transcribes it. No module of the backend imports a tool that does, none runs one as a program, and none is a
package the backend installs (the lock file lists every one)."""

import ast
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend" / "app"
# Packages (import names and distribution names) that download videos, read or cut media, or turn speech into text.
MEDIA = frozenset(
    {
        "yt_dlp", "yt-dlp", "youtube_dl", "youtube-dl", "pytube", "pytubefix", "you_get", "you-get",
        "ffmpeg", "ffmpeg_python", "ffmpeg-python", "imageio_ffmpeg", "imageio-ffmpeg", "av", "pydub", "moviepy",
        "whisper", "openai_whisper", "openai-whisper", "faster_whisper", "faster-whisper", "whisperx", "vosk",
        "speech_recognition", "speechrecognition", "pyannote", "pyannote-audio", "librosa", "torchaudio",
    }
)  # fmt: skip
# Programs that do the same, named as a string (a subprocess's argument).
PROGRAMS = re.compile(r"""["'](?:ffmpeg|ffprobe|yt-dlp|youtube-dl|you-get|whisper|sox)["']""")


def media_imports(source: str) -> list[str]:
    """The modules of MEDIA a module's source imports (absolute imports; a relative one is the backend's own)."""
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module)
    return [name for name in names if name.split(".")[0] in MEDIA]


def media_programs(source: str) -> list[str]:
    return [hit.group(0) for hit in PROGRAMS.finditer(source)]


def test_the_checks_find_what_they_look_for() -> None:
    source = "import os.path, yt_dlp\nfrom faster_whisper.x import y\nfrom . import av\nrun(['ffmpeg', '-i', a])\n"
    assert media_imports(source) == ["yt_dlp", "faster_whisper.x"]
    assert media_programs(source + 'run("yt-dlp", u)') == ["'ffmpeg'", '"yt-dlp"']


def test_no_backend_module_imports_a_media_tool_or_runs_a_media_program() -> None:
    modules = sorted(BACKEND.rglob("*.py"))
    assert len(modules) > 20  # the backend was read
    found = [
        f"{path.relative_to(ROOT)}: {name}"
        for path in modules
        for source in [path.read_text(encoding="utf-8")]
        for name in media_imports(source) + media_programs(source)
    ]
    assert found == []


def test_no_package_the_backend_installs_is_a_media_tool() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    installed = {package["name"].lower() for package in lock["package"]}
    assert {"fastapi", "sqlalchemy"} <= installed  # the lock was read
    assert sorted(installed & MEDIA) == []
