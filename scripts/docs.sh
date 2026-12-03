#!/usr/bin/env sh
# Serve pydoc for the integration, its dependencies and the stdlib.
# Usage: scripts/docs.sh   (PORT=9000 scripts/docs.sh to change port)
set -eu
cd "$(dirname "$0")/.."
PYTHONPATH=custom_components exec uv run --no-project --python 3.14 \
  --with-requirements requirements_test.txt \
  python -m pydoc -p "${PORT:-8000}"
