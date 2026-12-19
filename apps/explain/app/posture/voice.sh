#!/bin/sh
set -eu
i=0
while IFS= read -r line; do
  espeak-ng -v en-us -s 145 --stdout "$line" | ffmpeg -nostdin -loglevel error -y -i - -b:a 64k "$i.mp3"
  i=$((i+1))
done < cues.txt
