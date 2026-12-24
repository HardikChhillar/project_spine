"""One page in its own process, so a long read never blocks the app: python -m sheet_reader file.pdf 0 out.json [helper] [mm per point]"""
import json
import os
import sys

from .read import read

if __name__ == "__main__":
    path, page, out, *rest = sys.argv[1:]
    helper, known = (rest + ["", ""])[:2]
    data = json.dumps(read(path, int(page), helper or None, float(known) if known else None), separators=(",", ":"))
    with open(out + ".part", "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(out + ".part", out)
