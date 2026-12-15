"""Reproduce the fixed, speaker-disjoint subset of the Dusha crowd archive."""
import json
import re
import tarfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

from ml.data import HOME, ROOT, SOURCES, download, group_split, write_rows

BLOCK = 8 * 1024 * 1024
CACHE = HOME / "raw/chunks"
METADATA = {"test": 2626531840, "train": 29472759296}
WAV_BLOCKS = {"test": range(43), "train": range(480, 860)}


def fetch(i):
    for attempt in range(5):
        try:
            return fetch_block(i)
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def fetch_block(i):
    start = i * BLOCK
    path = CACHE / str(start)
    if path.exists() and path.stat().st_size == BLOCK:
        return
    end = start + BLOCK - 1
    with requests.get(SOURCES["crowd.tar"], headers={"Range": f"bytes={start}-{end}"},
                      stream=True, timeout=120) as response:
        response.raise_for_status()
        if response.headers.get("Content-Range") != f"bytes {start}-{end}/29968865280":
            raise ValueError("Unexpected Dusha archive version or range")
        body = response.content
        if len(body) != BLOCK:
            raise ValueError("Incomplete block")
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.replace(path)


def read_at(offset, size):
    result = bytearray()
    while size:
        index, pos = divmod(offset, BLOCK)
        with (CACHE / str(index * BLOCK)).open("rb") as stream:
            stream.seek(pos)
            chunk = stream.read(min(size, BLOCK - pos))
        if not chunk:
            raise ValueError("Truncated archive block")
        result.extend(chunk)
        offset += len(chunk)
        size -= len(chunk)
    return bytes(result)


def header(offset):
    return tarfile.TarInfo.frombuf(read_at(offset, 512), "utf-8", "strict")


def prepare():
    download("reviews.tsv")
    download("cedr.zip")
    CACHE.mkdir(parents=True, exist_ok=True)
    labels = {}
    with tarfile.open(download("paper_setups.tgz")) as archive:
        for name in ("paper_setups/crowd_large.jsonl", "paper_setups/test/crowd_test.jsonl"):
            for line in archive.extractfile(name):
                row = json.loads(line)
                labels[row["id"]] = (["positive", "sad", "angry", "neutral"].index(row["emotion"]),
                                     "test" if "/test/" in name else "train")
    rows = []
    reserved = set()
    for part, offset in METADATA.items():
        fetch((offset - 512) // BLOCK)
        info = header(offset - 512)
        if info.name != f"crowd_{part}/raw_crowd_{part}.jsonl":
            raise ValueError("Unexpected metadata location")
        blocks = WAV_BLOCKS[part]
        with ThreadPoolExecutor(5) as pool:
            list(pool.map(fetch, range(offset // BLOCK, (offset + info.size - 1) // BLOCK + 1)))
            list(pool.map(fetch, blocks))
        records = {}
        for line in read_at(offset, info.size).splitlines():
            row = json.loads(line)
            uid = row["hash_id"]
            if uid not in labels or labels[uid][1] != part or not row.get("source_id"):
                continue
            speaker = str(row["source_id"])
            if part == "test":
                reserved.add(speaker)
            elif speaker in reserved:
                continue
            transcript = row.get("speaker_text")
            if isinstance(transcript, str) and transcript.strip():
                records[uid] = (speaker, transcript)
        for i in blocks:
            data = read_at(i * BLOCK, BLOCK)
            for match in re.finditer(rb"crowd_(train|test)/wavs/([a-f0-9]{32})\.wav\x00", data):
                uid = match[2].decode()
                if uid not in records or match.start() % 512:
                    continue
                start = i * BLOCK + match.start()
                info = header(start)
                if start + 512 + info.size > blocks.stop * BLOCK:
                    continue
                speaker, transcript = records.pop(uid)
                split = part
                if part == "train" and group_split("speaker:" + speaker) == "validation":
                    split = "validation"
                path = HOME / "audio" / (uid + ".wav")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(read_at(start + 512, info.size))
                rows.append(dict(id=uid, path=str(path.relative_to(ROOT)), split=split, speaker=speaker,
                                 emotion=labels[uid][0], transcript=transcript, officialSplit=part,
                                 source="dusha_crowd", provenance="human", group=speaker))
        print(part, Counter((r["split"], r["emotion"]) for r in rows), flush=True)
    write_rows(HOME / "processed/audio.jsonl", rows)


if __name__ == "__main__":
    prepare()
