#!/bin/zsh
# Tests Daf from inside, against a sandbox Daf (never the real one), as its own app ("Daf Test",
# xyz.tiresia.daf.selftest, so Daf's settings, sign-in and keychain are never touched), and keeps a
# picture of each step:
#   ./selftest.sh BASE COOKIE [TOKEN]       → build/selftest/log.txt and *.png
#   ./selftest.sh BASE COOKIE TOKEN frame   → only the window's frame (Today, the Library, the sidebar)
#   ./selftest.sh BASE COOKIE TOKEN reader  → the frame, then an article up to focus mode (full screen)
#   ./selftest.sh BASE COOKIE TOKEN music   → the frame, then Music (the sandbox's made-up music, muted)
#   ./selftest.sh BASE COOKIE TOKEN edition → the frame, then the Edition's news desks on the Taste page
#   ./selftest.sh BASE COOKIE TOKEN video   → the frame, then a lecture and a video's View (the sandbox's made-up course, muted)
#   ./selftest.sh BASE COOKIE TOKEN learn   → the frame, then Learn's Courses and a course's classroom (the same made-up course)
#   ./selftest.sh BASE COOKIE TOKEN newer   → the frame, then Bold Word Starts, ⋯ › Imports and Sefaria's library (Sefaria answers)
#   ./selftest.sh BASE COOKIE TOKEN look    → the frame, then the new look: Today, Books, a book's page, Stats, the four Rooms and Preferences
#   ./selftest.sh BASE COOKIE TOKEN msrc    → the frame, then manga's Sources (the sandbox's made-up engine)
#   ./selftest.sh BASE COOKIE TOKEN notebook → the frame, then the Notebook beside an article, in an article's own window and beside a lecture
set -euo pipefail
cd "${0:A:h}"
(( $# >= 2 )) || { sed -n 2,15p $0 >&2; exit 2; }
mkdir -p build
DAF_TEST=1 ./build.sh > build/test-build.log 2>&1 || { echo "SELFTEST: the build failed" >&2; grep -E "error:" -A3 build/test-build.log | head -60 >&2; exit 1; }
APP="build/test/Daf Test.app"
OUT=$PWD/build/selftest; rm -rf $OUT; mkdir -p $OUT
ARGS=(-SelfTestBase "$1" -SelfTestCookie "c:$2")
(( $# >= 3 )) && ARGS+=(-SelfTestToken "t:$3")
(( $# >= 4 )) && ARGS+=(-SelfTestOnly "$4")
# the watchdog ends only its own run: one left behind (its kill can miss it) finds another run's mark, or none
print $$ > $OUT/.run
( sleep 900; [[ "$(cat $OUT/.run 2>/dev/null)" == $$ ]] && pkill -f "Daf Test.app/Contents/MacOS/Daf" ) 2>/dev/null & watchdog=$!
open -W -n "$APP" --args -SelfTestOut "$OUT" -ApplePersistenceIgnoreState YES "${ARGS[@]}"
rm -f $OUT/.run
kill $watchdog 2>/dev/null || true
# what the test build kept: its sign-in, its settings, its files
rm -rf ~/Library/HTTPStorages/xyz.tiresia.daf.selftest ~/Library/HTTPStorages/xyz.tiresia.daf.selftest.binarycookies \
    "$HOME/Library/Application Support/xyz.tiresia.daf.selftest"
defaults delete xyz.tiresia.daf.selftest >/dev/null 2>&1 || true
cat $OUT/log.txt
grep -q "SELFTEST passed" $OUT/log.txt
