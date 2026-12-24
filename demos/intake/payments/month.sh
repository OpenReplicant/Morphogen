#!/bin/sh
cd "$(dirname "$0")" || exit 1
m=$(date -d "last month" +%Y-%m)
python3 match.py "months/$m" > "months/$m/matched.csv"
grep -c "by hand" "months/$m/matched.csv" | mail -s "payments $m: by hand" office
