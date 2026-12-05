#!/usr/bin/env bash
# Builds PackIT-<version>-setup.exe (and a .zip of it) on Linux (or in GitHub Actions on ubuntu-latest).
# Needs: python3 with PySide6 (to draw the icon), pip, curl, mingw-w64, nsis.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
VERSION="$(python3 -c "import re;print(re.search(r'__version__ = \"(.+?)\"', open('$ROOT/app/packit/__init__.py').read()).group(1))")"
PBS_TAG="${PBS_TAG:-20251217}"
PY_VER="${PY_VER:-3.12.12}"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_TAG}/cpython-${PY_VER}%2B${PBS_TAG}-x86_64-pc-windows-msvc-install_only.tar.gz"
CACHE="${CACHE:-$ROOT/build/cache}"
STAGE="$ROOT/build/PackIT"
DIST="$ROOT/dist"
WHEELS=(PySide6-Essentials==6.12.1 shiboken6==6.12.1 numpy==2.5.5 manifold3d==3.5.5 pyqtgraph==0.14.0 PyOpenGL==3.1.10 colorama==0.4.6
        opencv-python-headless==5.1.0.95)

echo "== PackIT $VERSION"
mkdir -p "$CACHE/wheels" "$DIST"
rm -rf "$STAGE" && mkdir -p "$STAGE"

# 1. Windows Python runtime
if [ ! -s "$CACHE/python.tar.gz" ]; then
  echo "== downloading Python $PY_VER for Windows"
  curl -fsSL "$PBS_URL" -o "$CACHE/python.tar.gz"
fi
tar xzf "$CACHE/python.tar.gz" -C "$ROOT/build"
cp -r "$ROOT/build/python/." "$STAGE/"
rm -rf "$ROOT/build/python"
# trim the runtime: no tests, IDLE, Tk, pip, ensurepip, docs, headers
rm -rf "$STAGE"/Lib/test "$STAGE"/Lib/idlelib "$STAGE"/Lib/tkinter "$STAGE"/Lib/turtledemo "$STAGE"/Lib/ensurepip \
       "$STAGE"/Lib/site-packages/pip* "$STAGE"/include "$STAGE"/libs "$STAGE"/Scripts "$STAGE"/tcl "$STAGE"/Tools \
       "$STAGE"/DLLs/_tkinter.pyd "$STAGE"/DLLs/tcl*.dll "$STAGE"/DLLs/tk*.dll "$STAGE"/python.exe "$STAGE"/pythonw.exe \
       "$STAGE"/DLLs/*_test*.pyd "$STAGE"/LICENSE.txt
find "$STAGE/Lib" -name "__pycache__" -type d -prune -exec rm -rf {} +

# 2. Windows wheels, unpacked straight into site-packages
echo "== fetching wheels"
python3 -m pip download -q --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp \
  --no-deps -d "$CACHE/wheels" "${WHEELS[@]}"
SP="$STAGE/Lib/site-packages"
mkdir -p "$SP"
for w in "$CACHE"/wheels/*.whl; do
  python3 -m zipfile -e "$w" "$SP" >/dev/null
done

# 3. prune Qt to what PackIT uses (Widgets, SVG, OpenGL)
Q="$SP/PySide6"
keep_re='^(Qt6(Core|Gui|Widgets|Svg|SvgWidgets|OpenGL|OpenGLWidgets)\.dll|Qt(Core|Gui|Widgets|Svg|SvgWidgets|OpenGL|OpenGLWidgets)\.pyd|pyside6\.abi3\.dll|opengl32sw\.dll|d3dcompiler_47\.dll|msvcp.*\.dll|vcruntime.*\.dll|concrt.*\.dll|.*\.py)$'
for f in "$Q"/*; do
  b="$(basename "$f")"
  if [ -f "$f" ] && ! [[ "$b" =~ $keep_re ]]; then rm -f "$f"; fi
done
rm -rf "$Q"/qml "$Q"/metatypes "$Q"/resources "$Q"/include "$Q"/typesystems "$Q"/glue "$Q"/examples "$Q"/scripts \
       "$Q"/doc "$Q"/Qt/qml
find "$Q/translations" -type f ! -name "qtbase_*.qm" -delete 2>/dev/null || true
for d in "$Q"/plugins/*; do
  case "$(basename "$d")" in platforms|styles|imageformats|iconengines) ;; *) rm -rf "$d" ;; esac
done
find "$SP" -name "*.pyi" -delete
find "$SP" -name "tests" -type d -path "*numpy*" -prune -exec rm -rf {} +
rm -rf "$SP"/pyqtgraph/examples "$SP"/OpenGL/DLLS/*32*
# OpenCV: PackIT reads photos and markers only, so drop the video (FFmpeg) library
rm -f "$SP"/cv2/opencv_videoio_ffmpeg*.dll

# 4. the app itself
mkdir -p "$STAGE/app"
cp "$ROOT/app/main.py" "$STAGE/app/"
cp -r "$ROOT/app/packit" "$STAGE/app/"
find "$STAGE/app" -name "__pycache__" -type d -prune -exec rm -rf {} +
printf 'python312.zip\nLib\nDLLs\nLib\\site-packages\napp\nimport site\n' > "$STAGE/python312._pth"

# 5. launcher exe with icon and version info
QT_QPA_PLATFORM=offscreen python3 "$HERE/make_icon.py" "$ROOT/build/packit.ico" "$ROOT/app"
cp "$ROOT/build/packit.ico" "$ROOT/build/packitfile.ico"
IFS=. read -r V1 V2 V3 <<< "$VERSION"
sed -e "s/@V1@/$V1/g; s/@V2@/$V2/g; s/@V3@/$V3/g; s/@VERSION@/$VERSION/g" "$HERE/launcher.rc.in" > "$ROOT/build/launcher.rc"
(cd "$ROOT/build" && x86_64-w64-mingw32-windres launcher.rc -O coff -o launcher.res)
x86_64-w64-mingw32-gcc -O2 -municode -mwindows -s -o "$STAGE/PackIT.exe" "$HERE/launcher.c" "$ROOT/build/launcher.res" -lshell32
echo "== staged: $(du -sh "$STAGE" | cut -f1)"

# 6. installer
cp "$ROOT/build/packit.ico" "$HERE/packit.ico"
makensis -V2 -DVERSION="$VERSION" -DSRCDIR="$STAGE" -DOUTFILE="$DIST/PackIT-$VERSION-setup.exe" "$HERE/installer.nsi"
rm -f "$HERE/packit.ico"
echo "== built $DIST/PackIT-$VERSION-setup.exe ($(du -h "$DIST/PackIT-$VERSION-setup.exe" | cut -f1))"

# 7. the same installer in a zip, for places that won't download a bare .exe
(cd "$DIST" && rm -f "PackIT-$VERSION-setup.zip" && python3 -m zipfile -c "PackIT-$VERSION-setup.zip" "PackIT-$VERSION-setup.exe")
echo "== zipped $DIST/PackIT-$VERSION-setup.zip ($(du -h "$DIST/PackIT-$VERSION-setup.zip" | cut -f1))"
