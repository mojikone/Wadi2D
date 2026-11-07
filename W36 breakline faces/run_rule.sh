#!/bin/sh
# The rule's eight runs, then the diagnostics; each appends to results.jsonl and a failed run does not stop the next.
# usage: sh run_rule.sh            (from anywhere; one GPU run at a time)
here="$(cd "$(dirname "$0")" && pwd)"
py="/d/Mojtaba/Renardet/Wadi2D/.venv/Scripts/python"
run() { "$py" "$here/bank_runs.py" "$@" 2>&1 | grep -v -i "warn" | tail -n 1; }
for case in bidah faydh; do
  for dx in 20 10; do
    run "$case" "${case}_${dx}_none" "$dx" none
    run "$case" "${case}_${dx}_breakline" "$dx" breakline
  done
done
for case in bidah faydh; do
  for dx in 20 10; do
    run "$case" "${case}_${dx}_breakline_cap" "$dx" breakline_cap
  done
  run "$case" "${case}_10_breakline_z" 10 breakline_z
done
