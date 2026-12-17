"""Character features for inflected words missing from the transformer vocabulary."""
import re
from zlib import crc32

import torch
from torch import nn

BUCKETS = 32768


def fragments(text):
    indices = set()
    for word in re.findall("[а-яa-z]+", text.casefold().replace("ё","е"))[:256]:
        word = "^"+word+"$"
        for n in (3,4,5):
            indices.update(crc32(word[i:i+n].encode()) % BUCKETS for i in range(len(word)-n+1))
    return torch.tensor(sorted(indices) or [0],dtype=torch.long)


class FragmentHead(nn.Module):
    def __init__(self):
        super().__init__()
        self.lookup = nn.EmbeddingBag(BUCKETS, 48, mode="sum", sparse=True)
        nn.init.normal_(self.lookup.weight, std=.01)
        self.head = nn.Sequential(nn.LayerNorm(48),nn.Linear(48,64),nn.GELU(),nn.Linear(64,24))

    def forward(self, items):
        offsets = torch.tensor([0]+[len(x) for x in items[:-1]]).cumsum(0)
        return self.head(self.lookup(torch.cat(items), offsets))


class EmotionAdapter(nn.Module):
    """Combine word fragments with the frozen text transformer's representation."""
    indices = (0, 5, 8, 10)

    def __init__(self):
        super().__init__()
        self.lookup = nn.EmbeddingBag(BUCKETS, 32, mode="sum", sparse=True)
        nn.init.normal_(self.lookup.weight, std=.01)
        self.head = nn.Sequential(nn.LayerNorm(32), nn.Dropout(.35), nn.Linear(32, 4))
        self.context = nn.Sequential(nn.LayerNorm(128), nn.Dropout(.4), nn.Linear(128, 4))
        self.register_buffer("blend", torch.ones(4))
        self.register_buffer("offset", torch.zeros(4))

    def forward(self, items, context):
        offsets = torch.tensor([0]+[len(x) for x in items[:-1]]).cumsum(0)
        return self.head(self.lookup(torch.cat(items), offsets)) + self.context(context)

    def apply_scores(self, items, context, original):
        scores = original.clone()
        idx = list(self.indices)
        prediction = self(items, context).sigmoid()
        combined = original[:,idx].lerp(prediction, self.blend)
        scores[:,idx] = (combined.logit(eps=1e-6)+self.offset).sigmoid()
        return scores


class FragmentClassifier(nn.Module):
    """Binary classifier using character fragments and frozen context."""
    def __init__(self):
        super().__init__()
        self.lookup = nn.EmbeddingBag(BUCKETS, 1, mode="sum", sparse=True)
        nn.init.zeros_(self.lookup.weight)
        self.context = nn.Sequential(nn.LayerNorm(128), nn.Dropout(.35), nn.Linear(128, 1))

    def forward(self, items, z):
        sizes = torch.tensor([len(x) for x in items])
        offsets = sizes.cumsum(0)-sizes
        chars = self.lookup(torch.cat(items), offsets).flatten()
        return chars * (64/sizes.clamp(min=16)).sqrt() + self.context(z).flatten()


def praise_tail(text):
    """Only score an outcome following a standalone positive opening."""
    match = re.match(
        r"^(?:ну\s+)?(?:браво|спасибо|отлично|(?:просто )?супер|как здорово|прекрасно|"
        r"замечательно|вот это сервис|обожаю|класс|великолепно|какая забота)\b[\s!.,:—–-]+(.+)$",
        text.strip(), re.I | re.S)
    if not match or re.search(r"\b(?:но|однако|зато|хотя)\b",match[1],re.I):
        return ""
    return match[1].strip()
