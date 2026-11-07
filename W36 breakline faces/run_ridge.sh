#!/bin/sh
# The ridge-only diagnostic on the rule's four cases, after the rule; each appends to results.jsonl.
here="$(cd "$(dirname "$0")" && pwd)"
py="/d/Mojtaba/Renardet/Wadi2D/.venv/Scripts/python"
for case in faydh bidah; do
  for dx in 20 10; do
    "$py" "$here/bank_runs.py" "$case" "${case}_${dx}_breakline_ridge" "$dx" breakline_ridge 2>&1 | grep -v -i "warn" | tail -n 1
  done
done
