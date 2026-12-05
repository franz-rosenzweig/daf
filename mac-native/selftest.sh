#!/bin/zsh
# Tests Daf from inside, against a sandbox Daf (never the real one), as its own app ("Daf Test",
# xyz.tiresia.daf.selftest, so Daf's settings, sign-in and keychain are never touched), and keeps a
# picture of each step:
#   ./selftest.sh BASE COOKIE [TOKEN]       → build/selftest/log.txt and *.png
#   ./selftest.sh BASE COOKIE TOKEN frame   → only the window's frame (Today, the Library, the sidebar)
#   ./selftest.sh BASE COOKIE TOKEN reader  → the frame, then an article up to focus mode (full screen)
#   ./selftest.sh BASE COOKIE TOKEN msrc    → the frame, then manga's Sources (the sandbox's made-up engine)
set -euo pipefail
cd "${0:A:h}"
(( $# >= 2 )) || { sed -n 2,8p $0 >&2; exit 2; }
mkdir -p build
DAF_TEST=1 ./build.sh > build/test-build.log 2>&1 || { echo "SELFTEST: the build failed" >&2; grep -E "error:" -A3 build/test-build.log | head -60 >&2; exit 1; }
APP="build/test/Daf Test.app"
OUT=$PWD/build/selftest; rm -rf $OUT; mkdir -p $OUT
ARGS=(-SelfTestBase "$1" -SelfTestCookie "c:$2")
(( $# >= 3 )) && ARGS+=(-SelfTestToken "t:$3")
(( $# >= 4 )) && ARGS+=(-SelfTestOnly "$4")
( sleep 900; pkill -f "Daf Test.app/Contents/MacOS/Daf" ) 2>/dev/null & watchdog=$!
open -W -n "$APP" --args -SelfTestOut "$OUT" -ApplePersistenceIgnoreState YES "${ARGS[@]}"
kill $watchdog 2>/dev/null || true
# what the test build kept: its sign-in, its settings, its files
rm -rf ~/Library/HTTPStorages/xyz.tiresia.daf.selftest ~/Library/HTTPStorages/xyz.tiresia.daf.selftest.binarycookies \
    "$HOME/Library/Application Support/xyz.tiresia.daf.selftest"
defaults delete xyz.tiresia.daf.selftest >/dev/null 2>&1 || true
cat $OUT/log.txt
grep -q "SELFTEST passed" $OUT/log.txt
