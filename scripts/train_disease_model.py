"""Train the plant disease classifier (MobileNetV2 transfer learning, PyTorch).

Dataset layout (created by scripts/download_datasets.py --disease):
    datasets/disease/images/<ClassName>/*.jpg

Steps: image validation -> stratified 70/15/15 split -> augmentation ->
phase 1 (frozen backbone, train classifier) -> phase 2 (fine-tune the last
backbone blocks) with early stopping on validation accuracy -> single test
evaluation (accuracy, macro-F1, per-class report, confusion matrix) -> save.

Usage:
    python scripts/train_disease_model.py [--data datasets/disease/images]
        [--epochs-head 4] [--epochs-finetune 4] [--batch-size 32] [--device auto]

Outputs (ml_models/disease_detection/):
    model.pt              state_dict of the best model
    metadata.json         classes, preprocessing, metrics, training history
    confusion_matrix.png  test confusion matrix
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import disease_model as dm  # noqa: E402

OUT = ROOT / "ml_models" / "disease_detection"
SEED = 42
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def scan(data_dir: Path, min_per_class: int):
    from PIL import Image

    classes, samples, rejected = [], [], 0
    for cdir in sorted(p for p in data_dir.iterdir() if p.is_dir()):
        files = sorted(f for f in cdir.iterdir() if f.suffix.lower() in EXTS)
        good = []
        for f in files:
            try:
                with Image.open(f) as im:
                    im.verify()
                good.append(f)
            except Exception:
                rejected += 1
        if len(good) < min_per_class:
            print(f"  skipping class {cdir.name}: only {len(good)} valid images")
            continue
        classes.append(cdir.name)
        samples += [(str(f), len(classes) - 1) for f in good]
    return classes, samples, rejected


class ImageList:
    def __init__(self, samples, transform):
        self.samples, self.transform = samples, transform

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, i):
        from PIL import Image

        path, label = self.samples[i]
        with Image.open(path) as im:
            return self.transform(im.convert("RGB")), label


def run_epoch(net, loader, device, criterion, optimizer=None):
    import torch

    train = optimizer is not None
    net.train(train)
    total, correct, loss_sum = 0, 0, 0.0
    preds, labels = [], []
    with torch.set_grad_enabled(train):
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            out = net(x)
            loss = criterion(out, y)
            if train:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
            loss_sum += float(loss) * len(y)
            p = out.argmax(1)
            correct += int((p == y).sum())
            total += len(y)
            preds.append(p.cpu().numpy())
            labels.append(y.cpu().numpy())
    return loss_sum / total, correct / total, np.concatenate(preds), np.concatenate(labels)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=ROOT / "datasets" / "disease" / "images")
    ap.add_argument("--epochs-head", type=int, default=4)
    ap.add_argument("--epochs-finetune", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--min-per-class", type=int, default=50)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = ap.parse_args(argv)

    import torch
    from sklearn.metrics import classification_report, confusion_matrix, f1_score
    from sklearn.model_selection import train_test_split
    from torch import nn
    from torch.utils.data import DataLoader

    torch.manual_seed(SEED)
    if not args.data.exists():
        sys.exit(f"Dataset folder not found: {args.data}\nRun: python scripts/download_datasets.py --disease")
    classes, samples, rejected = scan(args.data, args.min_per_class)
    if len(classes) < 2:
        sys.exit("Need at least two classes with enough images.")
    labels = np.array([s[1] for s in samples])
    counts = {c: int((labels == i).sum()) for i, c in enumerate(classes)}
    print(f"{len(samples)} images, {len(classes)} classes, {rejected} rejected: {counts}")

    idx = np.arange(len(samples))
    tr_idx, tmp = train_test_split(idx, test_size=0.30, stratify=labels, random_state=SEED)
    va_idx, te_idx = train_test_split(tmp, test_size=0.50, stratify=labels[tmp], random_state=SEED)
    split = {k: [samples[i] for i in v] for k, v in {"train": tr_idx, "valid": va_idx, "test": te_idx}.items()}

    device = dm.select_device(args.device)
    print(f"Device: {device}")
    pin = device.type == "cuda"
    mk = lambda s, tf, sh: DataLoader(ImageList(s, tf), batch_size=args.batch_size, shuffle=sh,
                                      num_workers=args.workers, pin_memory=pin, persistent_workers=args.workers > 0)
    dl_tr = mk(split["train"], dm.train_transform(), True)
    dl_va = mk(split["valid"], dm.eval_transform(), False)
    dl_te = mk(split["test"], dm.eval_transform(), False)

    net = dm.build_model(len(classes), pretrained=True).to(device)
    tr_labels = labels[tr_idx]
    weights = len(tr_labels) / (len(classes) * np.bincount(tr_labels, minlength=len(classes)))
    criterion = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32, device=device), label_smoothing=0.05)

    history, best_acc, best_state = [], -1.0, None
    t_start = time.time()

    def phase(name, epochs, params, lr):
        nonlocal best_acc, best_state
        opt = torch.optim.AdamW(params, lr=lr, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs))
        stale = 0
        for ep in range(1, epochs + 1):
            t0 = time.time()
            tl, ta, _, _ = run_epoch(net, dl_tr, device, criterion, opt)
            vl, va, _, _ = run_epoch(net, dl_va, device, criterion)
            sched.step()
            history.append({"phase": name, "epoch": ep, "train_loss": round(tl, 4), "train_acc": round(ta, 4),
                            "valid_loss": round(vl, 4), "valid_acc": round(va, 4), "seconds": round(time.time() - t0, 1)})
            print(f"  [{name}] epoch {ep}: train acc {ta:.4f} loss {tl:.4f} | valid acc {va:.4f} loss {vl:.4f} "
                  f"({time.time() - t0:.0f}s)", flush=True)
            if va > best_acc:
                best_acc, stale = va, 0
                best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
            else:
                stale += 1
                if stale >= 2:
                    break

    for p in net.features.parameters():
        p.requires_grad = False
    phase("head", args.epochs_head, net.classifier.parameters(), 1e-3)
    for p in net.features[-5:].parameters():
        p.requires_grad = True
    phase("finetune", args.epochs_finetune, [p for p in net.parameters() if p.requires_grad], 1e-4)

    net.load_state_dict(best_state)
    _, test_acc, pred, true = run_epoch(net, dl_te, device, criterion)
    f1 = f1_score(true, pred, average="macro")
    report = classification_report(true, pred, target_names=classes, output_dict=True, zero_division=0)
    cm = confusion_matrix(true, pred, labels=list(range(len(classes))))
    print(f"Test accuracy {test_acc:.4f}, macro-F1 {f1:.4f}")

    OUT.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, OUT / "model.pt")
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 8))
        ax.imshow(cm, cmap="Greens")
        short = [c.replace("___", "\n") for c in classes]
        ax.set_xticks(range(len(classes)), short, rotation=90, fontsize=7)
        ax.set_yticks(range(len(classes)), short, fontsize=7)
        for i in range(len(classes)):
            for j in range(len(classes)):
                ax.text(j, i, int(cm[i, j]), ha="center", va="center", fontsize=7)
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Actual")
        ax.set_title("Test confusion matrix")
        fig.tight_layout()
        fig.savefig(OUT / "confusion_matrix.png", dpi=110)
        plt.close(fig)
    except Exception as exc:  # pragma: no cover
        print(f"Could not render confusion matrix: {exc}")

    meta = {
        "architecture": "MobileNetV2 (ImageNet-pretrained, torchvision) + Dropout + Linear head",
        "framework": f"PyTorch {torch.__version__}",
        "version": datetime.now(timezone.utc).strftime("%Y%m%d%H%M"),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "device": str(device),
        "classes": classes,
        "input": {"size": dm.IMAGE_SIZE, "resize": dm.RESIZE_TO, "mean": dm.IMAGENET_MEAN, "std": dm.IMAGENET_STD},
        "dataset": {"path": str(args.data), "images": len(samples), "rejected_images": rejected,
                    "per_class": counts, "split": {k: len(v) for k, v in split.items()},
                    "sources": ["PlantVillage (tomato, potato; CC BY-SA 3.0)",
                                "Rice leaf disease images, Project-AgML/rice_leaf_disease_classification_india (CC BY 4.0)"]},
        "training": {"epochs_head": args.epochs_head, "epochs_finetune": args.epochs_finetune,
                     "batch_size": args.batch_size, "history": history, "best_valid_acc": round(best_acc, 4),
                     "seconds": round(time.time() - t_start, 1), "class_weighted_loss": True},
        "test_metrics": {"accuracy": round(float(test_acc), 4), "f1_macro": round(float(f1), 4),
                         "per_class": {c: {k: round(v, 4) for k, v in report[c].items()} for c in classes}},
        "confusion_matrix": cm.tolist(),
        "environment": {"python": platform.python_version()},
        "limitations": "Images are mostly lab-style single-leaf photos (PlantVillage); accuracy on field photos "
                       "with complex backgrounds is expected to be lower. No healthy rice class is included.",
    }
    (OUT / "metadata.json").write_text(json.dumps(meta, indent=2))
    print(f"Saved {OUT / 'model.pt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
