#!/bin/bash
# Harbor verifier: grade /app/controller.py against the hidden conditions.
mkdir -p /logs/verifier
cd /tests
python3 -m thermofactory.verifier /app/controller.py /tests/conditions.json \
    --out /logs/verifier/reward.json --replay /logs/verifier/replay.json
python3 - <<'EOF'
import json
r = json.load(open("/logs/verifier/reward.json"))
open("/logs/verifier/reward.txt", "w").write(str(int(r["reward"])))
EOF
