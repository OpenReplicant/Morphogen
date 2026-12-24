#!/bin/sh
# prepare.sh FOLDER: fetches the three programs and what the cases are made of, at fixed commits, builds the toolboxes, and draws the cases.
# Nothing that is fetched is kept in this repository, and none of it is run here outside a container.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1/src" "$1/data" && cd "$1"
take() {        # NAME URL COMMIT
  [ -d "src/$1" ] || { git init -q "src/$1"; git -C "src/$1" fetch -q --depth 1 "$2" "$3"; git -C "src/$1" checkout -q FETCH_HEAD; }
  [ "$(git -C "src/$1" rev-parse HEAD)" = "$3" ]
}
take gron https://github.com/tomnomnom/gron 88a6234ea2d0c487090988182ad9a7cdf6def924
take heatshrink https://github.com/atomicobject/heatshrink 7d419e1fa4830d0b919b9b6a91fe2fb786cf3280
take pysbd https://github.com/nipunsadvilkar/pySBD 5905f13be4fc95f407b98392e0ec303617a33d86
for n in gron heatshrink pysbd; do
  podman build -q --target $n -t mgtest-pilot-$n --build-context "src=src/$n" -f "$here/Containerfile" "$here"
done
json=https://raw.githubusercontent.com/simdjson/simdjson-data/4197c425e857f0ec38e89822fdd0bd9ea21f4daf/jsonexamples
mkdir -p data/json data/ewt data/files
for f in small/jsoniter_scala/che-1.geo twitter_api_compact_response repeat google_maps_api_compact_response twitter_api_response \
    google_maps_api_response tree-pretty twitter_timeline github_events apache_builds numbers instruments random update-center twitterescaped twitter \
    mesh mesh.pretty citm_catalog canada marine_ik gsoc-2018; do
  o=data/json/$(basename $f).json; [ -s "$o" ] || curl -fsS --retry 8 --retry-all-errors -o "$o" "$json/$f.json"
done
for s in dev test; do
  o=data/ewt/$s.conllu
  [ -s $o ] || curl -fsS --retry 8 --retry-all-errors -o $o https://raw.githubusercontent.com/UniversalDependencies/UD_English-EWT/r2.19/en_ewt-ud-$s.conllu
done
# files of many kinds, for the compressor: what is in the Go image, which has a fixed digest
[ -s data/files/list ] || podman run --rm --network none -v "$here:/pilot:ro" -v "$PWD/data/files:/out" mgtest-pilot-gron python3 -I /pilot/cases.py files /out
python3 -I "$here/cases.py" draw "$PWD"
