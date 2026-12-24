#!/bin/sh
# Turn recordings/<n>.mp4 (or .m4a) into sounds/<n>.wav and deploy.
# <n> is the voice line number from voice_lines.json (1 dukey, 2 water, ...).
# (Or skip this: upload a recording on the camera page, http://<pi>:8080.)
#
#   scripts/update-sounds.sh            convert every recording, then deploy
#   scripts/update-sounds.sh 4          convert just voice line 4, then deploy
#   NO_DEPLOY=1 scripts/update-sounds.sh  convert only
#
# Each clip gets silence trimmed from both ends and its loudness evened out,
# so every button sounds about the same volume.
set -eu
cd "$(dirname "$0")/.."
PI=${PI:-192.168.86.104}

convert() {
  in=$1
  name=$(basename "$in"); name=${name%.*}
  out=sounds/$name.wav
  ffmpeg -loglevel error -y -i "$in" -vn -af "\
silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,\
areverse,\
silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,\
areverse,\
loudnorm=I=-14:TP=-1.5:LRA=11" \
    -ar 44100 -ac 2 -c:a pcm_s16le "$out"
  printf '%-22s -> %s (%ss)\n' "$in" "$out" \
    "$(ffprobe -v error -show_entries format=duration -of default=nk=1:nw=1 "$out" | cut -c1-4)"
}

found=0
for f in recordings/*.mp4 recordings/*.m4a; do
  [ -e "$f" ] || continue
  if [ $# -gt 0 ]; then
    n=$(basename "$f"); n=${n%.*}
    case " $* " in *" $n "*) ;; *) continue ;; esac
  fi
  convert "$f"; found=1
done
[ $found = 1 ] || { echo "no matching recordings in recordings/"; exit 1; }

[ "${NO_DEPLOY:-}" = 1 ] && exit 0
echo "deploying to $PI ..."
balena push "$PI" --detached | tail -1
