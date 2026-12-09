"""Check a generated FTP ZIP with the platform parser, without model or Docker calls."""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from problem.project_package import parse_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    raw = args.package.read_bytes()
    metadata, public = parse_package(raw)
    required = {
        "server/src/main.c", "server/src/protocol.c", "server/src/protocol.h",
        "server/src/net.c", "server/src/net.h", "server/Makefile",
        "client/src/client.py", "client/Makefile", "udp/python/server.py",
        "udp/python/client.py", "udp/chat-answer.txt", "report.md",
        "docs/Project Guide.txt", "tools/check.py",
    }
    missing = required - public.keys()
    if missing:
        parser.error("Missing FTP public files: " + ", ".join(sorted(missing)))
    if metadata["runtime"] != "ftp-demo":
        parser.error("Expected the ftp-demo runtime from this example")
    with zipfile.ZipFile(args.package) as archive:
        for name in ("grade.py", "ftp_cases.py", "student_process.py"):
            archive.read("private/" + name)
        if archive.read("private/grade.py").decode("utf-8") != public["tools/check.py"]:
            parser.error("Public smoke and private grading adapter have drifted")
    print(json.dumps({
        "status": "package_structure_valid",
        "archiveSha256": hashlib.sha256(raw).hexdigest(),
        "archiveBytes": len(raw),
        "publicFiles": len(public),
        "runtime": metadata["runtime"],
        "maxScore": metadata["max_score"],
        "dockerRun": False,
        "gradingRun": False,
        "note": "Structure check only; configure the runtime and grade a real submission separately.",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
