#!/bin/bash
# The whole backlog by itself: the first round, the open ones again with today's rules, then with the other readers too, and
# what could not be fetched once more. The app's figures go out every hour and at the end.
# Start it under launchd, or it dies when the Claude app restarts (28 Dec):
#   launchctl bootstrap gui/$(id -u) ~/auction-helper/fast/mac/night.plist   (Interactive: else macOS slows it)
cd "$(dirname "$0")/.."; PY=../venv/bin/python; export PATH=/opt/homebrew/bin:$PATH
( while true; do $PY mac/publish.py >> publish.log 2>&1; sleep 3000; done ) & P=$!
while pgrep -f "mac/run.py" > /dev/null; do sleep 30; done
QUICK=1 JOBS=6 $PY mac/run.py >> run.log 2>&1
AGAIN=1 QUICK=1 JOBS=6 $PY mac/run.py >> run.log 2>&1
AGAIN=1 JOBS=2 $PY mac/run.py >> run.log 2>&1
kill $P; $PY mac/publish.py >> publish.log 2>&1; echo "all done $(date)" >> run.log; launchctl remove auction.night
