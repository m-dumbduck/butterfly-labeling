"""Run one detector using a CSV or JSONL image manifest."""
import argparse
import csv
import json
import math
import re
from pathlib import Path
from time import perf_counter

MODELS = {
    "dino": "IDEA-Research/grounding-dino-tiny",
    "owl": "google/owlv2-base-patch16-ensemble",
    "qwen": "Qwen/Qwen3-VL-2B-Instruct",
}
QUERIES = {
    "dino": "butterfly. moth.",
    "owl": ["a photo of a butterfly", "a photo of a moth"],
    "qwen": (
        'Detect every adult butterfly and moth. Box only the visible parts. '
        'Ignore caterpillars, pupae and other insects. Return only a JSON array '
        'of objects with a "bbox_2d" key containing [x1,y1,x2,y2] normalized '
        'to 0-1000. Return [] if there are none.'
    ),
}


def box_from_corners(corners, scale):
    values = [float(value) / scale for value in corners]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Non-finite box")
    x1, y1, x2, y2 = [min(1, max(0, value)) for value in values]
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Degenerate box")
    return dict(left=x1, top=y1, width=x2 - x1, height=y2 - y1)


def parse_qwen(raw):
    raw = re.sub(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", r"\1", raw, flags=re.S)
    if raw.strip().casefold().rstrip(".") == "there are none":
        return []
    detections = json.loads(raw)
    if not isinstance(detections, list):
        raise ValueError("Expected a JSON array")
    return [box_from_corners(item["bbox_2d"], 1000) for item in detections]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("image_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--revision")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    if args.prompt_file and args.model != "qwen":
        parser.error("--prompt-file is only supported for qwen")

    import torch
    import transformers
    from huggingface_hub import HfApi
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoModelForZeroShotObjectDetection, AutoProcessor

    with args.manifest.open(newline="") as source:
        if args.manifest.suffix == ".jsonl":
            rows = [{"photo_id": row["photo_id"], "file": row["image_path"]}
                    for row in map(json.loads, source)]
        else:
            rows = list(csv.DictReader(source))
    rows = rows[:args.limit]
    if not rows or len({row["photo_id"] for row in rows}) != len(rows):
        raise ValueError("Manifest must contain unique photo IDs")

    model_id = MODELS[args.model]
    revision = args.revision or HfApi().model_info(model_id).sha
    is_qwen = args.model == "qwen"
    model_class = AutoModelForImageTextToText if is_qwen else AutoModelForZeroShotObjectDetection
    dtype = torch.bfloat16 if is_qwen and args.device.startswith("cuda") and torch.cuda.is_bf16_supported() else torch.float32
    processor_options = {"max_pixels": 1024 * 32 * 32} if is_qwen else {}
    processor = AutoProcessor.from_pretrained(model_id, revision=revision, **processor_options)
    model = model_class.from_pretrained(model_id, revision=revision, torch_dtype=dtype).to(args.device).eval()
    query = args.prompt_file.read_text().strip() if args.prompt_file else QUERIES[args.model]
    settings = dict(model=model_id, revision=revision, query=query, device=args.device,
                    dtype=str(dtype), torch=str(torch.__version__), transformers=transformers.__version__,
                    processor=json.loads(processor.image_processor.to_json_string()),
                    max_new_tokens=4096 if is_qwen else None, score_floor=None if is_qwen else 0.05)
    with args.output.open("x") as output:
        args.output.with_suffix(".settings.json").write_text(json.dumps(settings, indent=2))
        for row in rows:
            start = perf_counter()
            result = dict(photo_id=int(row["photo_id"]), boxes=None, error=None)
            try:
                with Image.open(args.image_root / row["file"]) as source:
                    image = source.convert("RGB")
                with torch.inference_mode():
                    if is_qwen:
                        messages = [{"role": "user", "content": [
                            {"type": "image", "image": image}, {"type": "text", "text": query}]}]
                        inputs = processor.apply_chat_template(
                            messages, tokenize=True, add_generation_prompt=True,
                            return_dict=True, return_tensors="pt").to(args.device)
                        generated = model.generate(**inputs, max_new_tokens=4096, do_sample=False)
                        result["raw"] = processor.decode(
                            generated[0, inputs.input_ids.shape[1]:], skip_special_tokens=True)
                        result["boxes"] = parse_qwen(result["raw"])
                    else:
                        prompts = [query] if args.model == "owl" else query
                        inputs = processor(images=image, text=prompts, return_tensors="pt").to(args.device)
                        predictions = processor.post_process_grounded_object_detection(
                            model(**inputs), threshold=0.05, target_sizes=[(image.height, image.width)])[0]
                        boxes = []
                        scores = []
                        for corners, score in zip(predictions["boxes"].tolist(), predictions["scores"].tolist()):
                            try:
                                x1, y1, x2, y2 = corners
                                box = box_from_corners(
                                    (x1 / image.width, y1 / image.height,
                                     x2 / image.width, y2 / image.height), 1)
                            except ValueError:
                                continue
                            boxes.append(box)
                            scores.append(score)
                        result.update(boxes=boxes, scores=scores)
            except Exception as error:
                result["error"] = f"{type(error).__name__}: {error}"
                print(f'{result["photo_id"]}: {result["error"]}', flush=True)
            result["seconds"] = perf_counter() - start
            output.write(json.dumps(result, allow_nan=False) + "\n")
            output.flush()


if __name__ == "__main__":
    main()
