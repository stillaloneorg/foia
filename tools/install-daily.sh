#!/bin/bash
# Make the dedicated clone of the data branch and write the launchd job that runs the daily
# export every day at 06:30 local time, then print the command that loads it. The job always
# runs tools/daily.sh as it is on origin/main (fetched into the clone at each run), never a
# working copy. It loads nothing by itself.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
clone=${FOIA_DAILY_CLONE:-"$HOME/FluxCapacitor/foia-daily"}
if [ ! -d "$clone/.git" ]; then
  git clone -q --branch data "${FOIA_REMOTE_URL:-$(git -C "$repo" remote get-url origin)}" "$clone"
fi
git -C "$clone" fetch -q origin main
git -C "$clone" cat-file -e origin/main:tools/daily.sh
label=org.stillalone.foia-daily
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/stillalone-foia-daily.log"
mkdir -p "$(dirname "$plist")" "$(dirname "$log")"

cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>-c</string>
    <string>set -e; git -C "\$FOIA_DAILY_CLONE" fetch -q origin main; git -C "\$FOIA_DAILY_CLONE" show origin/main:tools/daily.sh &gt; "\$FOIA_DAILY_CLONE/.git/foia-daily.sh"; exec /bin/bash "\$FOIA_DAILY_CLONE/.git/foia-daily.sh"</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>6</integer>
    <key>Minute</key>
    <integer>30</integer>
  </dict>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin</string>
    <key>FOIA_DAILY_CLONE</key>
    <string>$clone</string>
  </dict>
  <key>StandardOutPath</key>
  <string>$log</string>
  <key>StandardErrorPath</key>
  <string>$log</string>
</dict>
</plist>
EOF
plutil -lint "$plist" > /dev/null

echo "Wrote $plist"
echo "Load it with:"
echo "launchctl bootstrap gui/$(id -u) $plist"
echo "Run it once now with:"
echo "launchctl kickstart gui/$(id -u)/$label"
