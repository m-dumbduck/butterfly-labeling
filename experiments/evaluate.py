"""Score complete model runs, or export Contest JSONL."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from boxmetrics import counts, iou


def read_records(path):
    with path.open(newline="") as source:
        if path.suffix == ".jsonl":
            return keyed(map(json.loads, source))
        return keyed(csv.DictReader(source))


def keyed(rows):
    result = {}
    for row in rows:
        photo_id = int(row["photo_id"])
        if photo_id in result:
            raise ValueError(f"Duplicate photo_id {photo_id}")
        result[photo_id] = row
    return result


def select_boxes(prediction, threshold, nms_iou=None):
    if prediction["error"] is not None:
        return []
    if threshold is None and nms_iou is None:
        return prediction["boxes"]
    candidates = [(score, box) for box, score in
                  zip(prediction["boxes"], prediction["scores"], strict=True)
                  if threshold is None or score >= threshold]
    if nms_iou is None:
        return [box for _, box in candidates]
    kept = []
    for _, box in sorted(candidates, key=lambda item: item[0], reverse=True):
        if all(iou(box, previous) < nms_iou for previous in kept):
            kept.append(box)
    return kept


def score(rows, predictions, threshold, nms_iou=None):
    metrics = defaultdict(float)
    for photo_id, label in rows.items():
        truth = label["boxes"]
        if isinstance(truth, str):
            truth = json.loads(truth)
        prediction = predictions[photo_id]
        boxes = select_boxes(prediction, threshold, nms_iou)
        metrics["photos"] += 1
        metrics["errors"] += prediction["error"] is not None
        metrics["seconds"] += prediction["seconds"]
        if not truth:
            metrics["empty_photos"] += 1
            metrics["false_positive_photos"] += bool(boxes)
            metrics["false_positive_boxes_on_empty"] += len(boxes)
        for iou in (0.5, 0.75):
            for name, count in zip(("tp", "fp", "fn"), counts(truth, boxes, iou)):
                metrics[f"{name}@{iou}"] += count
    for iou in (0.5, 0.75):
        tp, fp, fn = (metrics[f"{name}@{iou}"] for name in ("tp", "fp", "fn"))
        metrics[f"f1@{iou}"] = 2 * tp / (2 * tp + fp + fn) if tp or fp or fn else 1.0
        metrics[f"precision@{iou}"] = tp / (tp + fp) if tp or fp else 0.0
        metrics[f"recall@{iou}"] = tp / (tp + fn) if tp or fn else 0.0
    return dict(metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--nms-iou", type=float)
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/annotations.jsonl")
    parser.add_argument("--photos", type=Path, default=ROOT / "data/manifest.jsonl")
    parser.add_argument("--legacy", action="store_true")
    parser.add_argument("--contest-output", type=Path)
    args = parser.parse_args()
    if args.nms_iou is not None and not 0 < args.nms_iou <= 1:
        parser.error("--nms-iou must be greater than 0 and at most 1")
    labels = read_records(args.manifest)
    if args.legacy:
        photos = read_records(args.photos)
        labels = {key: row for key, row in labels.items() if photos[key]["legacy_use_for_model_eval"]}
    with args.predictions.open() as source:
        predictions = keyed(map(json.loads, source))
    if missing := labels.keys() - predictions.keys():
        parser.error(f"Missing {len(missing)} predictions, e.g. {sorted(missing)[:5]}")
    if args.contest_output:
        if len(labels) != 400 or labels.keys() != predictions.keys():
            parser.error("Contest requires exactly the 400 IDs from its manifest")
        if any(row["error"] is not None for row in predictions.values()):
            parser.error("Resolve inference errors before exporting")
        output = "".join(
            json.dumps(dict(photo_id=photo_id, boxes=select_boxes(row, args.threshold, args.nms_iou), error=None)) + "\n"
            for photo_id, row in predictions.items()
        )
        if len(output.encode()) > 5 * 1024**2:
            parser.error("Contest JSONL exceeds 5 MiB")
        with args.contest_output.open("x") as destination:
            destination.write(output)
        return

    groups = defaultdict(dict)
    photos = read_records(args.photos)
    for photo_id, row in labels.items():
        groups[photos[photo_id]["source_group"]][photo_id] = row
    print(json.dumps(dict(
        threshold=args.threshold, nms_iou=args.nms_iou,
        all=score(labels, predictions, args.threshold, args.nms_iou),
        groups={name: score(rows, predictions, args.threshold, args.nms_iou) for name, rows in sorted(groups.items())}
    ), indent=2))


if __name__ == "__main__":
    main()
