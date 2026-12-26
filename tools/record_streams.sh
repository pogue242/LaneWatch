#!/bin/sh
# Record public Caltrans street cameras (no login; https://dot.ca.gov/conditions-of-use) without changing the video.  sh tools/record_streams.sh SECONDS PART
# Streets of the blockage test in California: new cities, picked on December 25, 2026 from pictures only, before the system saw any of them.
cd "$(dirname "$0")/../data/continuous/california" || exit 1
rec() { # name path: a new file for every connection, so a break is a gap and not a jump
  end=$(( $(date +%s) + S )); n=0; bad=0
  while [ $(( end - $(date +%s) )) -gt 20 ]; do
    ffmpeg -v error -nostdin -user_agent "street-camera-viewer/1.0" -rw_timeout 20000000 -i "https://wzmedia.dot.ca.gov/$2.stream/playlist.m3u8" -an -c:v copy -t $(( end - $(date +%s) )) -f matroska "${1}_${P}_$(date +%Y%m%d_%H%M%S).mkv" 2>>"record_$P.log"
    new=$(ls -t "${1}_${P}_"*.mkv 2>/dev/null | head -1); if [ -n "$new" ] && [ $(( $(date +%s) - $(stat -c %Y "$new") )) -lt 60 ]; then bad=0; else bad=$((bad+1)); fi
    n=$((n+1)); [ $bad -ge 3 ] && { echo "$1: three times no answer in a row, so stopping"; break; }; sleep $(( 30 * (bad + 1) ))          # the server may want us to stop: don't insist
  done; echo "$1 done, connections: $n"
}
S=$1; P=$2
rec emeryville_east D4/N123_at_40th_St_East_View & rec emeryville_west D4/N123_at_40th_St_West_View & rec bakersfield D6/204_8th_St &
rec solvang D5/246atAlisalRd & rec chico D3/32_Main_St_Chico_BUT32_EB & rec coronado D11/C304_SB_282_at_4th_and_Alameda_Coronado &
wait
