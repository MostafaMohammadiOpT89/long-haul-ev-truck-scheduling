#!/usr/bin/env bash
# Run in a shared checkout on Solstorm, using nodes allocated to you.
# bash cluster/run_all.sh experiments/plans/paper.json validation compute-4-1.local compute-4-2.local
# PYTHON may name a shared virtualenv executable; WORKERS defaults to 1 per node.
set -euo pipefail
if (( $# < 3 )); then
  echo "Usage: $0 PLAN NEW_BATCH_PREFIX NODE [NODE ...]" >&2
  exit 2
fi
plan=$1
prefix=$2
shift 2
[[ "$prefix" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || exit 2
root=$(pwd)
python_bin=${PYTHON:-python3}
workers=${WORKERS:-1}
total=$#
pids=()
batches=()
index=0
for node in "$@"; do
  [[ "$node" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || exit 2
  index=$((index + 1))
  batch="${prefix}_${index}"
  printf -v command 'cd %q && %q run_experiments.py %q --batch %q --shard %q --workers %q' \
    "$root" "$python_bin" "$plan" "$batch" "$index/$total" "$workers"
  ssh "$node" "$command" &
  pids+=("$!")
  batches+=("output/executions/$batch")
done
failed=0
for pid in "${pids[@]}"; do
  wait "$pid" || failed=1
done
if (( failed )); then
  echo "A worker failed. Inspect its batch and merge completed results explicitly." >&2
  exit 1
fi
"$python_bin" merge_results.py "${batches[@]}" --output "output/executions/${prefix}_merged"
