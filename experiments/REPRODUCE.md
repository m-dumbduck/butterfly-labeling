# Воспроизведение экспериментов

Команды выполняются из корня репозитория. Для пересчёта метрик достаточно Python 3.10. По умолчанию используются все 991 фото. Опция `--legacy` выбирает 934 краудсорсинговых фото.

```bash
results=experiments/results/hw5
python experiments/evaluate.py "$results/dino.jsonl" --threshold 0.40 --nms-iou 0.50
python experiments/evaluate.py "$results/owl.jsonl" --threshold 0.50 --nms-iou 0.50
python experiments/evaluate.py "$results/qwen-empty-first.jsonl"
```

Посчитать сетку порогов для детекторов можно по тем же JSONL. Передавайте порог через `--threshold`, а для оценки с NMS добавьте `--nms-iou 0.50`. Ошибки и время обработки записаны в строках предсказаний.

## Инференс

Для нового прогона нужен GPU. Использовались NVIDIA A100, PyTorch 2.9.1 с CUDA 12.8 и Transformers 5.19.0. Скрипт проверяет SHA256 фото по манифесту, затем последовательно запускает все конфигурации, используя сохранённые ревизии весов.

```bash
python -m venv build/venv
source build/venv/bin/activate
python -m pip install torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r experiments/requirements.txt
python labeling/scripts/download_images.py
bash experiments/run_hw5.sh 0
```

Аргумент `0` — индекс GPU. Предсказания, настройки и метрики записываются в `build/experiments/hw5/`. Модели используют RGB и штатные процессоры Transformers. Qwen запускается в BF16 на совместимой GPU, с лимитом 1 048 576 пикселей и генерацией без семплирования до 4096 новых токенов. Координаты всех моделей переводятся в нормализованные `left, top, width, height`. [Код запуска](run.py) · [Сохранённые настройки](results/hw5)

## Конкурсная посылка

```bash
export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=0
out=build/experiments/contest
python experiments/contest/prepare.py experiments/contest/dataset.jsonl "$out"
revision=$(python -c 'import json; print(json.load(open("experiments/contest/qwen-empty-first.settings.json"))["revision"])')
python experiments/run.py qwen "$out/manifest.csv" "$out" "$out/predictions.jsonl" \
    --revision "$revision" --prompt-file experiments/qwen-ablation/empty-first.txt
python experiments/reparse_qwen.py "$out/predictions.jsonl" "$out/reparsed.jsonl"
python experiments/evaluate.py "$out/reparsed.jsonl" \
    --manifest "$out/manifest.csv" --contest-output "$out/submission.jsonl"
```
