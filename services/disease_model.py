"""Shared MobileNetV2 definition + preprocessing for plant disease detection.

Used by scripts/train_disease_model.py and services/disease_service.py so
training and inference preprocess images identically. No Django imports.
"""
from __future__ import annotations

IMAGE_SIZE = 224
RESIZE_TO = 256
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def select_device(preference: str = "auto"):
    import torch

    if preference == "cpu":
        return torch.device("cpu")
    if preference in ("auto", "cuda") and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def build_model(num_classes: int, pretrained: bool = False, dropout: float = 0.2):
    from torch import nn
    from torchvision import models

    weights = models.MobileNet_V2_Weights.IMAGENET1K_V2 if pretrained else None
    net = models.mobilenet_v2(weights=weights)
    net.classifier = nn.Sequential(nn.Dropout(dropout), nn.Linear(net.last_channel, num_classes))
    return net


def eval_transform():
    from torchvision import transforms as T

    return T.Compose([
        T.Resize(RESIZE_TO),
        T.CenterCrop(IMAGE_SIZE),
        T.ToTensor(),
        T.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])


def train_transform():
    from torchvision import transforms as T

    return T.Compose([
        T.RandomResizedCrop(IMAGE_SIZE, scale=(0.6, 1.0)),
        T.RandomHorizontalFlip(),
        T.RandomVerticalFlip(),
        T.RandomRotation(20),
        T.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.2, hue=0.02),
        T.ToTensor(),
        T.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])
