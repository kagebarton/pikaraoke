#!/bin/bash
n="$1"; d=~/pikaraoke-songs
pk=$(ffmpeg -nostdin -hide_banner -i "$d/vocal/${n}---vocal.m4a" -i "$d/nonvocal/${n}---nonvocal.m4a" -filter_complex "[0:a][1:a]amix=inputs=2:normalize=0,ebur128=peak=true:framelog=quiet" -f null - 2>&1 | grep -A1 "True peak" | grep Peak | awk '{print $2}')
printf '%s\t%s\n' "$n" "$pk"
