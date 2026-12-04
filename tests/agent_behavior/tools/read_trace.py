"""List or extract a recorded JSON object; never execute recorded commands."""

import argparse
import gzip
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--record", help="Exact source name listed in the archive")
    parser.add_argument("--out", type=Path, help="New output file for one record")
    args = parser.parse_args()
    if bool(args.record) != bool(args.out):
        parser.error("--record and --out must be supplied together")
    with gzip.open(args.archive, "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if args.record is None:
                print(record["source"])
            elif record["source"] == args.record:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open("x", encoding="utf-8") as output:
                    json.dump(record["data"], output, ensure_ascii=False, indent=2)
                    output.write("\n")
                print(f"Extracted: {args.out}")
                return
    if args.record is not None:
        parser.error("Record was not found; no output was written")


if __name__ == "__main__":
    main()
