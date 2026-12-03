"""Dataset adapters. Original labels and provenance are never overwritten."""
import csv
import hashlib
import io
import json
import random
import re
import tarfile
import zipfile
from collections import Counter
from pathlib import Path

import requests

from ml.artifacts import digest
from ml.models import CATEGORIES
from ml.asr import DEFAULT_MODEL, MODELS

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".local/ml"
SOURCES = {
    "cedr.zip": "https://sagteam.ru/cedr/main.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
    "paper_setups.tgz": "https://cdn.chatwm.opensmodel.sberdevices.ru/dusha/paper_setups.tgz",
    "crowd.tar": "https://cdn.chatwm.opensmodel.sberdevices.ru/dusha/crowd.tar",
}


def download_asr(model=DEFAULT_MODEL):
    artifact = MODELS[model]
    path = ROOT / ".local/asr" / artifact["file"]
    expected = artifact["sha256"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if digest(path) != expected:
            raise ValueError("Existing Whisper weights have an unexpected checksum")
        print(f"Whisper {model} is already downloaded and verified")
        return
    temporary = path.with_suffix(".bin.part")
    offset = temporary.stat().st_size if temporary.exists() else 0
    url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + artifact["file"]
    with requests.get(url, stream=True, timeout=(30, 120), headers={"Range": f"bytes={offset}-"} if offset else {}) as response:
        response.raise_for_status()
        with temporary.open("ab" if offset and response.status_code == 206 else "wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)
    if digest(temporary) != expected:
        raise ValueError("Whisper checksum mismatch; the partial file was not promoted")
    temporary.replace(path)
    (path.parent / (model + ".json")).write_text(json.dumps({"model": "whisper-" + model, "url": url, "sha256": expected}, indent=2))


def download(name):
    raw = HOME / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / name
    if path.exists():
        return path
    temporary = path.with_suffix(path.suffix + ".part")
    offset = temporary.stat().st_size if temporary.exists() else 0
    with requests.get(SOURCES[name], stream=True, timeout=(30, 120),
                      headers={"Range": f"bytes={offset}-"} if offset else {}) as response:
        response.raise_for_status()
        append = offset > 0 and response.status_code == 206
        with temporary.open("ab" if append else "wb") as out:
            for block in response.iter_content(1024 * 1024):
                out.write(block)
    temporary.replace(path)
    return path


def group_split(group):
    value = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) % 10
    return "test" if value == 0 else "validation" if value == 1 else "train"


def cedr_rows(path):
    with zipfile.ZipFile(path) as archive:
        for partition in ("train", "test"):
            for line in archive.read(f"main/{partition}.jsonl").splitlines():
                row = json.loads(line)
                original_labels = row["labels"]
                label_ids = {"joy": 0, "sadness": 1, "surprise": 2, "fear": 3, "anger": 4}
                labels = [label_ids.get(v, v) for v in original_labels]
                if labels and (len(labels) != 1 or labels[0] not in (0, 1, 4)):
                    continue
                group = re.sub(r"\W+", " ", row["text"].casefold()).strip()
                yield dict(text=row["text"], emotion={0: 0, 1: 1, 4: 2}[labels[0]] if labels else 3,
                           source="cedr", provenance="human", originalLabels=original_labels, group=group,
                           split="test" if partition == "test" else
                           ("validation" if group_split(group) == "validation" else "train"))


def massive_rows(path):
    with tarfile.open(path) as archive:
        member = next(m for m in archive if m.name.endswith("/ru-RU.jsonl"))
        for line in archive.extractfile(member):
            row = json.loads(line)
            intent = row["intent"]
            # Only explicitly supported intents are mapped. Unknown is NOT a negative category label.
            if intent not in {"play_music", "play_audiobook", "play_podcasts", "play_radio"}:
                continue
            category = "book" if intent == "play_audiobook" else "music"
            yield dict(text=row["utt"], wanted=[category], source="massive", provenance="human",
                       originalLabels={"intent": intent, "slots": row.get("annot_utt")},
                       group=f"massive:{row['id']}",
                       split={"train": "train", "dev": "validation", "test": "test"}[row["partition"]])


def context_rows(count=2000):
    """Agent-authored template data; grouped by wording family, never a human benchmark."""
    prefixes = ["", "Сейчас мне грустно. ", "Я радуюсь. ", "Я злюсь. ", "Устал после работы. ",
                "Сегодня обычный день. ", "Хочу сменить настроение. ", "Не знаю, чем заняться. "]
    verbs = ["Хочу", "Посоветуй", "Подбери", "Мне хочется", "Помоги выбрать", "Можешь предложить",
             "Ищу", "На вечер нужно", "Давай найдём", "Что насчёт"]
    phrases = {"movie": ["фильм", "кино", "что-нибудь посмотреть", "комедию", "лёгкий фильм", "сериал", "добрую комедию"],
               "music": ["музыку", "песни", "что-нибудь послушать", "спокойную музыку", "альбом"],
               "book": ["книгу", "роман", "что-нибудь почитать", "интересную книгу", "рассказ"],
               "activity": ["занятие на улице", "прогулку", "активность", "занятие дома", "занятие на вечер"]}
    negatives = {"movie": ["не хочу смотреть фильмы", "не хочу фильмы", "фильмы не предлагай", "без кино", "не хочется сериалов"],
                 "music": ["не предлагай музыку", "не хочу музыку", "музыку не предлагай", "без музыки", "песни не нужны"],
                 "book": ["книги мне не нужны", "не хочу книгу", "читать не хочу", "книги не предлагай", "без книг"],
                 "activity": ["не хочу никуда идти", "не хочу гулять", "без прогулок", "активности не предлагай", "занятия не нужны"]}
    theme_phrases = {"comedy": "хочу посмеяться", "relax": "чтобы расслабиться", "science-fiction": "про фантастику",
                     "fantasy": "в жанре фэнтези", "jazz": "люблю джаз", "rock": "интересует рок",
                     "nature": "хочу побыть на природе", "sport": "хочу позаниматься спортом",
                     "reading": "интересует чтение", "walking": "люблю гулять", "science": "интересует наука",
                     "space": "про космос", "drawing": "люблю рисовать", "photography": "интересует фотография",
                     "social": "хочу пообщаться", "ambient": "интересует эмбиент", "classical": "люблю классику",
                     "adventure": "люблю приключения", "animation": "люблю анимацию", "family": "для всей семьи",
                     "spider-man": "про человека-паука", "music": "интересует музыка"}
    catalog = json.loads((ROOT / "ai-service/data/catalog.json").read_text(encoding="utf-8-sig"))
    allowed = {tag for item in catalog for tag in item["tags"]}
    compatible = {"movie": {"comedy", "science-fiction", "fantasy", "animation", "adventure", "family", "spider-man", "space"},
                  "music": {"relax", "jazz", "rock", "ambient", "classical", "music"},
                  "book": {"reading", "science", "space", "fantasy", "science-fiction", "adventure", "spider-man"},
                  "activity": {"nature", "sport", "walking", "drawing", "photography", "social", "relax"}}
    rng = random.Random(42)
    seen = set()
    while len(seen) < count:
        verb_index = rng.randrange(len(verbs))
        category = rng.choice(CATEGORIES)
        other = rng.choice([None] * 4 + [c for c in CATEGORIES if c != category])
        excluded = rng.choice([None] * 4 + [c for c in CATEGORIES if c not in (category, other)])
        theme = rng.choice([None] + sorted(allowed & compatible[category]))
        mode = rng.randrange(10)
        wanted = [category] + ([other] if other else [])
        group = f"template:{verb_index}"
        extra_themes = []
        if mode < 2:
            contexts = ["после работы", "после учёбы", "после встречи", "после разговора", "сегодня утром", "вечером", "в выходной", "в дороге"]
            feelings = ["я устал", "мне грустно", "мне радостно", "я раздражён", "всё нормально", "хочется отдохнуть", "нет сил", "у меня хорошее настроение"]
            feeling = rng.choice(feelings)
            text = rng.choice(prefixes) + feeling + " " + rng.choice(contexts)
            group = "no-intent:" + feeling
            wanted, other, excluded, theme = [], None, None, None
        elif mode == 2:
            negative = rng.choice(negatives[category])
            text = rng.choice(prefixes) + negative
            group = "negative-only:" + negative
            wanted, other, excluded, theme = [], None, category, None
        else:
            phrase = rng.choice(phrases[category])
            text = rng.choice(prefixes) + verbs[verb_index] + " " + phrase
            if "комеди" in phrase:
                extra_themes.append("comedy")
            if "прогулк" in phrase:
                extra_themes.append("walking")
        if other:
            phrase = rng.choice(phrases[other])
            text += " или " + phrase
            if "комеди" in phrase:
                extra_themes.append("comedy")
        if excluded and mode != 2:
            negative = rng.choice(negatives[excluded])
            text = text + ", но " + negative if rng.random() < .5 else negative + ", " + text
        if theme and mode != 2:
            text += ". " + theme_phrases[theme]
        if text in seen:
            continue
        seen.add(text)
        # All variants of one request wording stay together. Fixed held-out wording families.
        split = ("test" if verb_index == 9 else "validation" if verb_index == 8 else "train") if group.startswith("template:") else group_split(group)
        yield dict(text=text, wanted=wanted,
                   excluded=[excluded] if excluded else [], themes=sorted(set(extra_themes + ([theme] if theme else []))),
                   source="contextiq", provenance="agent_template", group=group, split=split)


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


def prepare_text():
    rows = list(cedr_rows(download("cedr.zip"))) + list(massive_rows(download("massive.tar.gz"))) + list(context_rows())
    # Preserve official test partitions; remove duplicates from training, never move test into training.
    test_text = {re.sub(r"\W", "", r["text"].casefold()) for r in rows if r["split"] == "test"}
    rows = [r for r in rows if r["split"] == "test" or re.sub(r"\W", "", r["text"].casefold()) not in test_text]
    write_rows(HOME / "processed/text.jsonl", rows)
    manifest = {"sources": {n: {"url": SOURCES[n], "sha256": digest(HOME / "raw" / n)}
                            for n in ("cedr.zip", "massive.tar.gz")},
                "counts": dict(Counter(f"{r['source']}/{r['split']}" for r in rows)), "seed": 42,
                "annotationNotice": "ContextIQ examples are agent-authored templates, not independent human annotations."}
    (HOME / "processed/data-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps(manifest["counts"], ensure_ascii=False), flush=True)


def prepare_audio(limit=40000):
    """Reads official aggregated labels, raw TSV speaker IDs and selected WAVs from Crowd."""
    setup = download("paper_setups.tgz")
    labels = {}
    with tarfile.open(setup) as archive:
        for name in ("paper_setups/crowd_large.jsonl", "paper_setups/test/crowd_test.jsonl"):
            for line in archive.extractfile(name):
                row = json.loads(line)
                labels[row["id"]] = ({"positive": 0, "sad": 1, "angry": 2, "neutral": 3}[row["emotion"]],
                                     "test" if "/test/" in name else "train")
    archive_path = download("crowd.tar")
    records = []
    with tarfile.open(archive_path) as archive:
        metadata = [m for m in archive if m.isfile() and m.name.endswith(".jsonl") and "raw_crowd" in m.name]
        for member in metadata:
            text = io.TextIOWrapper(archive.extractfile(member), encoding="utf-8-sig")
            if member.name.endswith(".jsonl"):
                records.extend(json.loads(line) for line in text)
            else:
                records.extend(csv.DictReader(text, delimiter="\t" if member.name.endswith(".tsv") else ","))
        if not records:
            raise ValueError("Dusha archive has no speaker metadata; cannot safely split by speaker")
        names = {Path(m.name).stem: m for m in archive.getmembers() if m.isfile() and m.name.endswith(".wav")}
        candidates = {}
        test_speakers = {str(r["source_id"]) for r in records if r.get("hash_id") in labels and labels[r["hash_id"]][1] == "test"}
        for record in records:
            identifier = str(record.get("hash_id") or record.get("id") or record.get("audio_id") or "")
            # source_id is the original speaker; annotator_id identifies a rater, not a speaker.
            speaker = record.get("source_id")
            if identifier not in labels or not speaker or identifier not in names:
                continue
            emotion, partition = labels[identifier]
            if partition != "test" and str(speaker) in test_speakers:
                continue
            candidates[identifier] = dict(id=identifier, speaker=str(speaker), emotion=emotion,
                                          officialSplit=partition, transcript=record.get("speaker_text") or "")
        if not candidates:
            raise ValueError(f"No usable speaker IDs in Dusha metadata. Available columns: {list(records[0])}")
        selected = []
        rng = random.Random(42)
        buckets = {}
        for row in candidates.values():
            row["split"] = "test" if row["officialSplit"] == "test" else (
                "validation" if group_split("speaker:" + row["speaker"]) == "validation" else "train")
            buckets.setdefault((row["split"], row["emotion"]), []).append(row)
        for (split, _), bucket in sorted(buckets.items()):
            rng.shuffle(bucket)
            quota = max(1, int(limit * {"train": .8, "validation": .1, "test": .1}[split] / 4))
            selected.extend(bucket[:quota])
        for row in selected:
            member = names[row["id"]]
            out = HOME / "audio" / (row["id"] + ".wav")
            out.parent.mkdir(parents=True, exist_ok=True)
            if not out.exists():
                out.write_bytes(archive.extractfile(member).read())
            row.update(path=str(out.relative_to(ROOT)), source="dusha_crowd", provenance="human", group=row["speaker"])
    write_rows(HOME / "processed/audio.jsonl", selected)
    manifest_path = HOME / "processed/audio-manifest.json"
    manifest_path.write_text(json.dumps({"seed": 42, "speakerField": "source_id", "limit": limit,
        "sources": {n: {"url": SOURCES[n], "sha256": digest(HOME / "raw" / n)} for n in ("crowd.tar", "paper_setups.tgz")},
        "counts": dict(Counter(r["split"] for r in selected)),
        "speakers": {p: len({r["speaker"] for r in selected if r["split"] == p}) for p in ("train", "validation", "test")}}, indent=2))
    print("Prepared audio:", dict(Counter((r["split"], r["emotion"]) for r in selected)), flush=True)
