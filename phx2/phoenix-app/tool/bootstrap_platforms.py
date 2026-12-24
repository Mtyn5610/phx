"""Generate platform projects without overwriting authored Dart source."""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
# Windows Flutter is a .bat launcher; resolve the exact SDK executable via PATHEXT.
flutter = shutil.which("flutter") or shutil.which("flutter.bat")
if flutter is None:
    raise SystemExit("Flutter SDK not found on PATH")
with tempfile.TemporaryDirectory() as tmp:
    project = Path(tmp) / "phoenix_app"
    subprocess.run([flutter, "create", "--no-pub", "--platforms=android,ios,windows",
                    "--project-name=phoenix_app", "--org=org.phoenixapp", str(project)],
                   check=True, shell=False)
    for platform in ("android", "ios", "windows"):
        dest = root / platform
        if not dest.exists():
            shutil.copytree(project / platform, dest)
    manifest = root / "android/app/src/main/AndroidManifest.xml"
    data = manifest.read_text(encoding="utf-8")
    if "android.permission.INTERNET" not in data:
        data = data.replace("<application", '<uses-permission android:name="android.permission.INTERNET" />\n    <application', 1)
        manifest.write_text(data, encoding="utf-8")
