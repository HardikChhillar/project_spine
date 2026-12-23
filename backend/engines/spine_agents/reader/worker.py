"""The separate process: file on stdin, reading as JSON on stdout. Exit 3 means a message for the person."""

from __future__ import annotations

import resource
import sys

from spine_agents.reader.model import ReadError
from spine_agents.reader.read import read


def main() -> int:
    resource.setrlimit(resource.RLIMIT_CPU, (70, 70))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
    try:
        out = read(sys.stdin.buffer.read(), int(sys.argv[1]), sys.argv[2] or None)
    except ReadError as exc:
        sys.stdout.write(str(exc))
        return 3
    sys.stdout.write(out.model_dump_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
