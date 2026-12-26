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

    # Generated Flutter 3.29.3 Android host. Refuse to overwrite custom activities.
    app = root / "android/app"
    activity = app / "src/main/kotlin/org/phoenixapp/phoenix_app/MainActivity.kt"
    template = (root / "tool/ndk/MainActivity.kt").read_text(encoding="utf-8")
    existing = activity.read_text(encoding="utf-8")
    if existing != template and existing != (project / "android/app" / activity.relative_to(app)).read_text(encoding="utf-8"):
        raise SystemExit("Unexpected Android host; review MainActivity.kt")
    activity.write_text(template, encoding="utf-8")
    gradle = app / "build.gradle.kts"
    if not gradle.exists():
        gradle = app / "build.gradle"
    if "tool/ndk/CMakeLists.txt" not in gradle.read_text(encoding="utf-8"):
        with gradle.open("a", encoding="utf-8") as out:
            out.write("""
    android {
        externalNativeBuild {
            cmake {
                path = file("../../tool/ndk/CMakeLists.txt")
            }
        }
    }
    """)

cmake = root / "windows/CMakeLists.txt"
if "add_library(phoenix_mini " not in cmake.read_text(encoding="utf-8"):
    with cmake.open("a", encoding="utf-8") as out:
        out.write("""
add_library(phoenix_mini SHARED "../../phoenix-model/native/bridge.cpp")
target_compile_features(phoenix_mini PRIVATE cxx_std_17)
target_compile_options(phoenix_mini PRIVATE /EHsc)
install(TARGETS phoenix_mini RUNTIME DESTINATION "${INSTALL_BUNDLE_LIB_DIR}" COMPONENT Runtime)
""")
