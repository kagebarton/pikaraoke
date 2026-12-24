#!/bin/bash
# usage: [BUILT=built.json] testall.sh [group...]; unit suite of each squash's tree, 8 at a time
cd "$(dirname "$0")"; mkdir -p res
one(){ n=$1;c=$2; t=$(git -C /home/ken/projects/pikaraoke rev-parse $c^{tree}); if grep -qs "^$t " passed.txt; then echo "$n: $(grep "^$t " passed.txt | head -1 | cut -d" " -f2-) (cached)"; return; fi;d=$PWD/t-$n; rm -rf "$d"; mkdir "$d"; git -C /home/ken/projects/pikaraoke archive $c | tar -x -C "$d"
 (cd "$d"; timeout 280 /home/ken/miniconda3/envs/pik/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/browser --continue-on-collection-errors >../res/$n.txt 2>&1); rm -rf "$d"; l=$(tail -1 res/$n.txt); echo "$n: $l"; if [[ $l =~ ^[0-9]+\ passed && ! $l =~ (failed|error) ]]; then echo "$t $l" >> passed.txt; fi; }
export -f one
python3 - "$@" <<'P' | xargs -P8 -L1 bash -c 'one $0 $1'
import json,os,sys
for n,c in json.load(open(os.environ.get("BUILT","result.json")))["final"]:
    if len(sys.argv)<2 or n in sys.argv[1:]: print(n,c)
P
