#!/usr/bin/env bash
# Build and install the server with playerbots and the extractors, natively on macOS.
#
# Layout it expects (siblings of this repo):
#   <root>/mangos-classic   this repo
#   <root>/playerbots       the playerbots fork, used in place of CMake's fetch of upstream master
#   <root>/server           install target: bin/, etc/ (and later data/, logs/), never committed
#
# Usage: singleplayer/build.sh [--clean]
#   --clean   delete the build folder first (a full rebuild, about 4 minutes on an M3 Pro)
# Environment: WOW_CLASSIC_ROOT overrides <root>; BUILD_TYPE overrides RelWithDebInfo.
#
# The server is built with playerbots' test framework (GenerateBotTests, which upstream leaves off), so
# singleplayer/bottest.sh can run bot tests on it. The define goes in through CMAKE_CXX_FLAGS, with
# no source change to switch it on. Nothing runs unless a test is asked for.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
PLAYERBOTS="$ROOT/playerbots"
BUILD="$REPO/build"
PREFIX="$ROOT/server"
BUILD_TYPE="${BUILD_TYPE:-RelWithDebInfo}"

die() { echo "build.sh: $*" >&2; exit 1; }

[[ "$(uname -s)" == Darwin ]] || die "this script is for macOS"
[[ -d "$PLAYERBOTS/playerbot" ]] || die "no playerbots checkout at $PLAYERBOTS"
command -v brew >/dev/null || die "Homebrew is required"

missing=()
for f in cmake ninja ccache boost mysql@8.4 openssl@3; do
  brew --prefix "$f" >/dev/null 2>&1 || missing+=("$f")
done
# ICU: CMaNGOS needs uc, i18n and data; use the newest versioned keg (icu4c@79 and so on).
ICU_ROOT="$(ls -d "$(brew --prefix)"/opt/icu4c@* 2>/dev/null | sort -V | tail -1 || true)"
[[ -n "$ICU_ROOT" ]] || missing+=("icu4c@79")
(( ${#missing[@]} == 0 )) || die "missing Homebrew packages: ${missing[*]} (brew install ${missing[*]})"

if [[ "${1:-}" == "--clean" ]]; then
  rm -rf "$BUILD"
fi

echo "mangos-classic: $(git -C "$REPO" rev-parse --short HEAD) ($(git -C "$REPO" branch --show-current))"
echo "playerbots:     $(git -C "$PLAYERBOTS" rev-parse --short HEAD) ($(git -C "$PLAYERBOTS" branch --show-current))"
echo "ICU:            $ICU_ROOT"
echo "install to:     $PREFIX"

MYSQL="$(brew --prefix mysql@8.4)"
cmake -G Ninja -S "$REPO" -B "$BUILD" \
  -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DBUILD_PLAYERBOTS=ON \
  -DBUILD_AHBOT=ON \
  -DCMAKE_CXX_FLAGS=-DGenerateBotTests \
  -DBUILD_EXTRACTORS=ON \
  -DFETCHCONTENT_SOURCE_DIR_PLAYERBOTS="$PLAYERBOTS" \
  -DBoost_ARCHITECTURE=-arm64 \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
  -DICU_ROOT="$ICU_ROOT" \
  -DCMAKE_PREFIX_PATH="$(brew --prefix);$MYSQL" \
  -DOPENSSL_ROOT_DIR="$(brew --prefix openssl@3)" \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache

cmake --build "$BUILD" --parallel "$(sysctl -n hw.ncpu)"
cmake --install "$BUILD"

echo "Installed: $PREFIX/bin (mangosd, realmd, tools/) and $PREFIX/etc (*.conf.dist)"
