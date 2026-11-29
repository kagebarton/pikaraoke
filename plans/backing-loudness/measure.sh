#!/bin/bash
# Usage: measure.sh <song.mp4>  -> TSV: name full_I mix50_I nonvocal_I vocal_I
set -u
song="$1"
dir=$(dirname "$song")
base=$(basename "$song"); stem="${base%.*}"
v="$dir/vocal/${stem}---vocal.m4a"
n="$dir/nonvocal/${stem}---nonvocal.m4a"
I() { grep -A2 "Integrated loudness" | grep " I:" | awk '{print $2}'; }
full=$(ffmpeg -nostdin -hide_banner -i "$song" -vn -af ebur128=framelog=quiet -f null - 2>&1 | I)
mix=$(ffmpeg -nostdin -hide_banner -i "$v" -i "$n" -filter_complex \
  "[0:a]volume=0.5[v];[v][1:a]amix=inputs=2:normalize=0,ebur128=framelog=quiet" -f null - 2>&1 | I)
nv=$(ffmpeg -nostdin -hide_banner -i "$n" -af ebur128=framelog=quiet -f null - 2>&1 | I)
vo=$(ffmpeg -nostdin -hide_banner -i "$v" -af ebur128=framelog=quiet -f null - 2>&1 | I)
printf '%s\t%s\t%s\t%s\t%s\n' "$stem" "$full" "$mix" "$nv" "$vo"
