#!/bin/bash
# Smoke-test one built Harbor task without Docker: run its solution, then its verifier, using
# temporary stand-ins for /app, /tests and /logs. Needs root (it creates those three paths) and
# python3 with numpy and scipy. Usage: sudo scripts/check_task.sh tasks/nosim/THM-H01
set -euo pipefail
TASK=$(cd "$1" && pwd)
for d in /app /tests /logs; do
  if [ -e "$d" ]; then echo "$d already exists; run this in a throwaway container or VM"; exit 1; fi
done
trap 'rm -rf /app /tests /logs' EXIT
mkdir -p /app /logs/verifier
cp -r "$TASK/tests" /tests
cp "$TASK/environment/controller_template.py" /app/
[ -d "$TASK/environment/devsim" ] && cp -r "$TASK/environment/devsim" /app/devsim
bash "$TASK/solution/solve.sh"
[ -d /app/devsim ] && python3 /app/devsim/run_dev.py /app/controller.py
bash /tests/test.sh
echo "reward.txt: $(cat /logs/verifier/reward.txt)"
