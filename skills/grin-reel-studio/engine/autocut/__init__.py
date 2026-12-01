# GRIN Reels — © 2026 Ernest Grin (GRIN studio). All rights reserved.
# Licensed, not sold: see LICENSE.md. Redistribution or resale is prohibited.

# python, ffmpeg and ffprobe set up by the skill's grin-setup.sh live in ~/.grin-reels/bin
import os as _os

for _bin in (_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.realpath(__file__)))), "bin"),
             _os.path.join(_os.path.expanduser("~"), ".grin-reels", "bin")):
    if _os.path.isfile(_os.path.join(_bin, "ffprobe")) and _bin not in _os.environ.get("PATH", "").split(_os.pathsep):
        _os.environ["PATH"] = _bin + _os.pathsep + _os.environ.get("PATH", "")
