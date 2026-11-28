"""Download and verify the 400 official Contest images."""
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit
from urllib.request import urlopen

from PIL import Image


def download(row):
    photo_id = row["photo_id"]
    url = row["photo_url"]
    path = urlsplit(url).path
    suffix = Path(path).suffix.lower()
    name = f"{photo_id}{suffix}"
    destination = ROOT / "images" / name
    temporary = destination.with_suffix(suffix + ".part")
    for attempt in range(3):
        try:
            if not destination.exists():
                with urlopen(url, timeout=30) as source:
                    temporary.write_bytes(source.read())
                with Image.open(temporary) as image:
                    image.load()
                temporary.replace(destination)
            else:
                with Image.open(destination) as image:
                    image.load()
            return {"photo_id": photo_id, "file": f"images/{name}"}
        except (OSError, ValueError):
            if attempt == 2:
                raise
            sleep(2 ** attempt)


if __name__ == "__main__":
    ROOT = Path(sys.argv[2])
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
    ids = [row["photo_id"] for row in rows]
    if len(rows) != 400 or len(set(ids)) != 400:
        raise ValueError("Expected 400 unique Contest IDs")
    for row in rows:
        url = urlsplit(row["photo_url"])
        if url.scheme != "https" or url.hostname != "inaturalist-open-data.s3.amazonaws.com":
            raise ValueError(f"Unexpected photo URL for {row['photo_id']}")
        if Path(url.path).parent.name != str(row["photo_id"]):
            raise ValueError(f"URL does not match photo ID {row['photo_id']}")
    (ROOT / "images").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        manifest = list(pool.map(download, rows))
    with (ROOT / "manifest.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, ["photo_id", "file"])
        writer.writeheader()
        writer.writerows(manifest)
    print(f"{len(manifest)} images verified")
