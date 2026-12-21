#!/usr/bin/env bash
# Run from the checkout with Python 3.12, the studio dependencies and Node on PATH.
set -euo pipefail
export PYTHONUTF8=1 OPENBLAS_NUM_THREADS=1
python -c "from ink.glyphs import glyph; print('CJK:', glyph('课', 'brush')[0])"
python -m unittest discover -s tests -v
for suite in repaint browser editor interactions drawing player documents; do
    node "tests/$suite.mjs" python
done
