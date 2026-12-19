#!/usr/bin/env bash
# On the Colab VM: set up, then run scripts/colab/$1.sh. Leaves its exit code in /content/logs/job.exit.
set -euo pipefail
trap 'echo $? > /content/logs/job.exit' EXIT
cd /content/relapse
bash scripts/colab/setup.sh > /content/logs/setup.log 2>&1 || { tail -n 20 /content/logs/setup.log; exit 1; }
grep VERSIONS /content/logs/setup.log | tail -n 1
bash "scripts/colab/$1.sh"
