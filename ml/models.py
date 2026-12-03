import torch
from torch import nn

EMOTIONS = ["happy", "sad", "angry", "neutral"]
CATEGORIES = ["movie", "music", "book", "activity"]
SCHEMA_VERSION = 1


class TextCNN(nn.Module):
    def __init__(self, vocab_size: int, themes: list[str]):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, 128, padding_idx=0)
        self.convs = nn.ModuleList([nn.Conv1d(128, 128, k, padding=k // 2) for k in (3, 5, 7)])
        self.mlp = nn.Sequential(nn.Linear(256, 128), nn.ReLU(), nn.Dropout(.3), nn.Linear(128, 64), nn.ReLU())
        self.heads = nn.ModuleDict({name: nn.Linear(64, size) for name, size in
                                  [("emotion", 4), ("wanted", 4), ("excluded", 4), ("themes", len(themes))]})

    def forward(self, tokens):
        mask = tokens.ne(0).unsqueeze(1)
        x = self.embedding(tokens).transpose(1, 2)
        for conv in self.convs:
            x = torch.relu(conv(x)) * mask
        mean = x.sum(2) / mask.sum(2).clamp_min(1)
        maximum = x.masked_fill(~mask, -1e4).amax(2)
        pooled = self.mlp(torch.cat([mean, maximum], 1))
        return {name: head(pooled) for name, head in self.heads.items()}


class TextEmotionCNN(TextCNN):
    """Separate emotion training leaves the deployed intent heads untouched."""
    def forward(self, tokens):
        return super().forward(tokens)["emotion"]


class AudioCNN(nn.Module):
    def __init__(self):
        super().__init__()
        blocks = []
        channels = [1, 32, 64, 96, 128]
        for before, after in zip(channels, channels[1:]):
            blocks.extend([nn.Conv2d(before, after, 3, padding=1), nn.BatchNorm2d(after),
                           nn.ReLU(), nn.MaxPool2d(2)])
        self.features = nn.Sequential(*blocks, nn.AdaptiveAvgPool2d(1), nn.Flatten())
        self.head = nn.Sequential(nn.Linear(128, 128), nn.ReLU(), nn.Dropout(.3),
                                  nn.Linear(128, 64), nn.ReLU(), nn.Linear(64, 4))

    def forward(self, x):
        return self.head(self.features(x))


class RankMLP(nn.Module):
    def __init__(self, size=18):
        super().__init__()
        self.layers = nn.Sequential(nn.Linear(size, 64), nn.ReLU(), nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 1))

    def forward(self, x):
        return self.layers(x).squeeze(-1)
