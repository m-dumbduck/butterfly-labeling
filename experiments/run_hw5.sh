set -euo pipefail
export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$1"
python=python
root=data
out=build/experiments/hw5
"$python" labeling/scripts/download_images.py --verify-only
mkdir -p "$out"
score() {
    local predictions="$1" name="$2"
    shift 2
    "$python" experiments/evaluate.py "$out/$predictions.jsonl" "$@" > "$out/$name-full.json"
    "$python" experiments/evaluate.py "$out/$predictions.jsonl" --legacy "$@" > "$out/$name-legacy.json"
}
for spec in dino owl qwen qwen-empty-first qwen-lookalikes; do
    model="${spec%%-*}"
    revision=$("$python" -c 'import json,sys; print(json.load(open(sys.argv[1]))["revision"])' "experiments/results/hw5/$model.settings.json")
    echo "Starting $spec"
    args=()
    if [[ "$spec" != "$model" ]]; then
        args=(--prompt-file "experiments/qwen-ablation/${spec#qwen-}.txt")
    fi
    "$python" -u experiments/run.py "$model" "$root/manifest.jsonl" "$root" "$out/$spec.jsonl" --revision "$revision" "${args[@]}"
    case "$spec" in
        dino)
            for threshold in 0.30 0.40 0.45 0.50 0.55 0.60 0.65 0.70 0.75 0.80; do
                score dino "dino-$threshold" --threshold "$threshold"
            done
            score dino dino-0.40-nms-0.50 --threshold 0.40 --nms-iou 0.50
            ;;
        owl)
            for threshold in 0.15 0.50; do
                score owl "owl-$threshold" --threshold "$threshold"
                score owl "owl-$threshold-nms-0.50" --threshold "$threshold" --nms-iou 0.50
            done
            ;;
        qwen)
            "$python" experiments/reparse_qwen.py "$out/qwen.jsonl" "$out/qwen-reparsed.jsonl"
            score qwen-reparsed qwen
            ;;
        *) score "$spec" "$spec" ;;
    esac
done
echo 'HW5 evaluation complete'
