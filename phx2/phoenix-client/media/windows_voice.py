"""Optional, silent Windows Desktop TTS through MediaPipeline only."""
import argparse
import asyncio
import base64
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import wave

from .media_pipeline import MediaPipeline

VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")
SAMPLE = "Phoenix local audio check."
LIMIT = 2 * 1024 * 1024


def _worker(request):
    if sys.platform != "win32":
        raise RuntimeError("Windows required")
    import ctypes
    folder = ctypes.create_unicode_buffer(1024)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(folder, len(folder)) < len(folder):
        raise RuntimeError("System directory unavailable")
    exe = Path(folder.value) / "WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).with_suffix(".ps1").read_text(encoding="ascii")
    fixed = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    try:
        proc = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-EncodedCommand", fixed],
                              input=(json.dumps(request) + "\n").encode("ascii"), cwd=folder.value,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15,
                              creationflags=subprocess.CREATE_NO_WINDOW, shell=False)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("Voice worker unavailable or timed out") from None
    absent = {3: "No matching desktop token", 6: "Vendor or language not verified",
              7: "Local engine not verified", 8: "Local voice files not verified"}
    if proc.returncode in absent and request["op"] == "list":
        print(absent[proc.returncode], file=sys.stderr)
        return b""
    if proc.returncode or len(proc.stdout) > LIMIT:
        raise RuntimeError("Local voice unavailable")
    return proc.stdout


def installed():
    names = _worker({"op": "list"}).splitlines()
    return tuple(name for name in VOICES if names.count(name.encode()) == 1)


def check_wave(data):
    if (type(data) is not bytes or not 44 <= len(data) <= LIMIT or data[:4] != b"RIFF"
            or data[8:12] != b"WAVE" or int.from_bytes(data[4:8], "little") != len(data) - 8):
        raise ValueError("Invalid WAV")
    # Accept only the PCM framing used by the local engine. No metadata/trailing chunks.
    size = int.from_bytes(data[16:20], "little")
    pos = 20 + size
    if (data[12:16] != b"fmt " or size not in (16, 18) or data[pos:pos+4] != b"data"
            or int.from_bytes(data[pos+4:pos+8], "little") != len(data) - pos - 8
            or (len(data) - pos) % 2):
        raise ValueError("Invalid WAV framing")
    try:
        with wave.open(io.BytesIO(data)) as stream:
            frames, rate = stream.getnframes(), stream.getframerate()
            if (stream.getnchannels() != 1 or stream.getsampwidth() != 2
                    or not 8000 <= rate <= 48000 or not 0 < frames <= 30 * rate):
                raise ValueError("Invalid PCM format")
            pcm = stream.readframes(frames)
            if len(pcm) != 2 * frames or not any(pcm):
                raise ValueError("Empty or incomplete PCM")
            return frames, rate
    except (wave.Error, EOFError, RuntimeError):
        raise ValueError("Invalid WAV") from None


class _DesktopVoice:
    def __init__(self, name):
        if name not in VOICES:
            raise ValueError("Unsupported voice")
        self.name = name

    async def synthesize(self, text, language="fa", voice="default"):
        if language != "en-US" or voice not in ("default", self.name):
            raise ValueError("Unsupported voice or locale")
        if (type(text) is not str or not re.fullmatch(r"[A-Za-z0-9 .,!?-]{1,160}", text)
                or not re.search("[A-Za-z]", text)):
            raise ValueError("Bounded plain English text required")
        data = await asyncio.to_thread(_worker, dict(op="wav", voice=self.name, locale=language, text=text))
        check_wave(data)
        return data


def desktop_pipeline(name, moderator):
    return MediaPipeline(tts=_DesktopVoice(name), moderator=moderator)


class _FixtureReview:
    """Structural check only for the fixed public diagnostic sentence."""
    async def allow(self, kind, content):
        return kind == "audio" and check_wave(content)[0] > 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", choices=VOICES)
    parser.add_argument("--consent", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.smoke) != args.consent:
        parser.error("Supply both --smoke VOICE and --consent, or neither")
    try:
        names = installed()
        if not args.smoke:
            print(json.dumps({"en-US": names, "fa-IR": []}))
            return 0
        if args.smoke not in names:
            print("SKIP: requested local voice not verified")
            return 3
        pipeline = desktop_pipeline(args.smoke, _FixtureReview())
        data = asyncio.run(pipeline.synthesize_voice_reply(SAMPLE, "en-US", consent=args.consent))
        frames, rate = check_wave(data)
        print("WAV verified", args.smoke, "en-US", len(data), "bytes", frames, "frames", rate, "Hz")
        return 0
    except (OSError, RuntimeError, ValueError):
        print("Local speech check unavailable", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
