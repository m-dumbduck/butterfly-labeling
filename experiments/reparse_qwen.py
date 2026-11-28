"""Recover explicit empty Qwen answers from saved predictions without inference."""
import argparse
import json
from pathlib import Path

from run import parse_qwen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    total = recovered = remaining = 0
    with args.predictions.open() as source, args.output.open("x") as output:
        for line in source:
            if not line.endswith("\n"):
                break
            row = json.loads(line)
            total += 1
            if row["error"] and isinstance(row.get("raw"), str):
                try:
                    boxes = parse_qwen(row["raw"])
                except (ValueError, TypeError, KeyError):
                    pass
                else:
                    row.update(boxes=boxes, error=None, original_error=row["error"])
                    recovered += 1
            remaining += row["error"] is not None
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{total} predictions, {recovered} recovered, {remaining} errors remain")


if __name__ == "__main__":
    main()
