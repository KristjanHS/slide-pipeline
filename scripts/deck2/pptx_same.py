#!/usr/bin/env python3
"""Exit 0 iff two pptx files hold the same zip members (zip metadata ignored); the old-path
check the receipt hash cannot make — the receipt holds no pt sizes.

    pptx_same.py <a.pptx> <b.pptx | REV:path>
"""

import hashlib
import io
import subprocess
import sys
import zipfile


def digest(arg: str) -> str:
    if ":" in arg:
        data = subprocess.run(
            ["git", "show", arg], capture_output=True, check=True
        ).stdout
        z = zipfile.ZipFile(io.BytesIO(data))
    else:
        z = zipfile.ZipFile(arg)
    return hashlib.sha256(b"".join(z.read(n) for n in sorted(z.namelist()))).hexdigest()


if __name__ == "__main__":
    a, b = digest(sys.argv[1]), digest(sys.argv[2])
    print("content", "OK" if a == b else "DIFFERS", a[:12], b[:12])
    raise SystemExit(a != b)
