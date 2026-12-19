#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

usage() {
  cat <<'USAGE'
Usage: bash scripts/build_desktop_mac.sh [--skip-frontend] [--skip-runtime]

  --skip-frontend  Reuse frontend/dist instead of rebuilding the frontend.
  --skip-runtime   Reuse dist/staging/runtime instead of reinstalling Python packages.
  -h, --help       Show this help.
USAGE
}

SKIP_FRONTEND=0
SKIP_RUNTIME=0
while (($#)); do
  case "$1" in
    --skip-frontend) SKIP_FRONTEND=1 ;;
    --skip-runtime) SKIP_RUNTIME=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$REPO_ROOT/dist"
STAGING_RUNTIME="$DIST_DIR/staging/runtime"
RESOURCES_RUNTIME="$REPO_ROOT/desktop/src-tauri/resources/runtime"
FRONTEND_DIST="$REPO_ROOT/frontend/dist"
TAURI_DIR="$REPO_ROOT/desktop/src-tauri"
TARGET_DIR="$TAURI_DIR/target"

cd "$REPO_ROOT"

# Avoid inheriting stale machine-specific settings while assembling the runtime.
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
unset PROJ_LIB PROJ_DATA GDAL_DATA PYTHONPATH PYTHONHOME PYTHONUSERBASE VIRTUAL_ENV
export PYTHONNOUSERSITE=1

case "$(uname -m)" in
  arm64)
    ARTIFACT_ARCH="arm64"
    UV_ARCH="aarch64"
    ;;
  x86_64)
    ARTIFACT_ARCH="x86_64"
    UV_ARCH="x86_64"
    ;;
  *)
    echo "Unsupported Mac architecture: $(uname -m)" >&2
    exit 1
    ;;
esac

VERSION="$(/usr/bin/python3 -c 'import json; print(json.load(open("desktop/src-tauri/tauri.conf.json", encoding="utf-8"))["version"])')"
if [[ -z "$VERSION" ]]; then
  echo "Could not read the desktop version from tauri.conf.json." >&2
  exit 1
fi

find_managed_python() {
  local uv_dir candidate candidate_name candidate_python candidate_info
  uv_dir="$(uv python dir)"
  [[ -d "$uv_dir" ]] || return 1

  for candidate in "$uv_dir"/cpython-3.12*; do
    [[ -d "$candidate" ]] || continue
    candidate_name="$(basename "$candidate")"
    [[ "$candidate_name" == *"$UV_ARCH"* ]] || continue

    candidate_python=""
    for candidate_python in "$candidate/bin/python3.12" "$candidate/bin/python3" "$candidate/bin/python"; do
      [[ -x "$candidate_python" ]] && break
    done
    [[ -x "$candidate_python" ]] || continue

    candidate_info="$("$candidate_python" -c 'import platform, sys; print(f"{sys.version_info.major}.{sys.version_info.minor}:{platform.machine()}")' 2>/dev/null)" || continue
    if [[ "$candidate_info" == "3.12:$(uname -m)" ]]; then
      BASE_PYTHON_DIR="$candidate"
      BASE_PYTHON="$candidate_python"
      return 0
    fi
  done
  return 1
}

if (( ! SKIP_FRONTEND )); then
  echo "==> [1/5] Building frontend and syncing static assets..."
  pnpm --dir frontend run build:sync
else
  echo "==> [1/5] Skipping frontend build."
fi

if [[ ! -f "$FRONTEND_DIST/index.html" ]]; then
  echo "Missing frontend/dist/index.html. Build the frontend or remove --skip-frontend." >&2
  exit 1
fi

if (( ! SKIP_RUNTIME )); then
  echo "==> [2/5] Finding uv-managed standalone Python 3.12 for $ARTIFACT_ARCH..."
  if ! find_managed_python; then
    echo "No matching uv-managed Python 3.12 found; installing one with uv..."
    uv python install 3.12
    if ! find_managed_python; then
      echo "Could not find a uv-managed CPython 3.12 for $(uname -m) under 'uv python dir'." >&2
      exit 1
    fi
  fi

  echo "Using: $BASE_PYTHON_DIR"
  rm -rf -- "$STAGING_RUNTIME"
  mkdir -p "$STAGING_RUNTIME"
  ditto "$BASE_PYTHON_DIR" "$STAGING_RUNTIME"

  TARGET_PYTHON="$STAGING_RUNTIME/bin/python3"
  if [[ ! -x "$TARGET_PYTHON" ]]; then
    TARGET_PYTHON="$STAGING_RUNTIME/bin/python3.12"
  fi
  if [[ ! -x "$TARGET_PYTHON" ]]; then
    echo "The copied Python runtime has no executable under runtime/bin/." >&2
    exit 1
  fi

  echo "==> [3/5] Installing project extras into the isolated runtime..."
  uv pip install --system --python "$TARGET_PYTHON" --break-system-packages '.[cli,geo,studio]'
else
  echo "==> [2/5] Reusing staged Python runtime."
  TARGET_PYTHON="$STAGING_RUNTIME/bin/python3"
  if [[ ! -x "$TARGET_PYTHON" ]]; then
    TARGET_PYTHON="$STAGING_RUNTIME/bin/python3.12"
  fi
  if [[ ! -x "$TARGET_PYTHON" ]]; then
    echo "Missing dist/staging/runtime/bin/python3; run once without --skip-runtime." >&2
    exit 1
  fi
fi

SITE_PACKAGES="$STAGING_RUNTIME/lib/python3.12/site-packages"
STATIC_DIR="$SITE_PACKAGES/gis_agent/server/static"
if [[ ! -d "$SITE_PACKAGES/gis_agent/server" ]]; then
  echo "The staged runtime is missing gis_agent/server; install the project before packaging." >&2
  exit 1
fi

echo "==> Syncing frontend files into the packaged Python service..."
rm -rf -- "$STATIC_DIR"
mkdir -p "$STATIC_DIR"
ditto "$FRONTEND_DIST" "$STATIC_DIR"

if (( ! SKIP_RUNTIME )); then
  echo "==> [4/5] Removing test and cache files from the runtime..."
  for relative_path in \
    "lib/python3.12/test" \
    "lib/python3.12/tkinter" \
    "lib/python3.12/idlelib" \
    "lib/python3.12/ensurepip" \
    "lib/python3.12/turtledemo" \
    "tcl"; do
    rm -rf -- "$STAGING_RUNTIME/$relative_path"
  done

  find "$SITE_PACKAGES" -type d \( -name tests -o -name test -o -name docs -o -name examples \) -prune -exec rm -rf {} +
  find "$STAGING_RUNTIME" -type d -name __pycache__ -prune -exec rm -rf {} +
  find "$STAGING_RUNTIME" -type f \( -name '*.pyc' -o -name '*.pyo' -o -name '*.pdb' \) -delete

  echo "==> Running clean-environment import self-check..."
  CHECK_CODE="$(cat <<'PY'
import sys
from pathlib import Path
import fastapi, uvicorn, geopandas, pyogrio, rasterio, shapely, scipy, matplotlib, cartopy
import gis_agent.server.app

runtime = Path(sys.prefix).resolve()
modules = (fastapi, uvicorn, geopandas, pyogrio, rasterio, shapely, scipy, matplotlib, cartopy, gis_agent.server.app)
for module in modules:
    location = Path(module.__file__).resolve()
    assert location.is_relative_to(runtime), f"{module.__name__} loaded outside runtime: {location}"
assert sys.version_info[:2] == (3, 12), sys.version
print("PORTABLE_RUNTIME_IMPORTS_OK:", sys.executable)
PY
)"
  (
    cd "$DIST_DIR"
    env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \
      "$TARGET_PYTHON" -s -c "$CHECK_CODE"
  )
else
  echo "==> [4/5] Skipping runtime install, cleanup, and import self-check."
fi

echo "==> Copying the staged runtime into Tauri resources..."
rm -rf -- "$RESOURCES_RUNTIME"
mkdir -p "$RESOURCES_RUNTIME"
ditto "$STAGING_RUNTIME" "$RESOURCES_RUNTIME"

echo "==> [5/5] Building the macOS .app with Tauri..."
pnpm --dir desktop install
pnpm --dir desktop tauri build --bundles app --config src-tauri/tauri.release.conf.json

APP_BUNDLE="$TARGET_DIR/release/bundle/macos/OpenGIS Studio.app"
if [[ ! -d "$APP_BUNDLE" ]]; then
  echo "Tauri did not produce the expected app bundle: $APP_BUNDLE" >&2
  exit 1
fi

if [[ "$ARTIFACT_ARCH" == "arm64" ]]; then
  echo "==> Applying an ad-hoc signature to the Apple Silicon app bundle..."
  codesign --force --deep --sign - "$APP_BUNDLE"
  codesign --verify --deep --strict "$APP_BUNDLE"
fi

echo "==> Creating read-only .dmg from the signed app bundle..."
mkdir -p "$DIST_DIR"
DMG_DEST="$DIST_DIR/OpenGIS-Studio-$VERSION-$ARTIFACT_ARCH.dmg"
DMG_STAGE="$(mktemp -d "${TMPDIR:-/tmp}/opengis-dmg.XXXXXX")"
trap 'rm -rf -- "$DMG_STAGE"' EXIT
ditto "$APP_BUNDLE" "$DMG_STAGE/OpenGIS Studio.app"
ln -s /Applications "$DMG_STAGE/Applications"
hdiutil create -volname "OpenGIS Studio" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_DEST"
rm -rf -- "$DMG_STAGE"
trap - EXIT

echo "==> macOS package ready: $DMG_DEST ($(du -h "$DMG_DEST" | awk '{print $1}'))"
