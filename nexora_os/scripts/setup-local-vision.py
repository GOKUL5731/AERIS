"""Download the approved local Hugging Face vision models without API keys."""
from __future__ import annotations

import argparse

from huggingface_hub import snapshot_download


MODELS = {
    "florence": "microsoft/Florence-2-base-ft",
    "showui": "showlab/ShowUI-2B",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="*", choices=sorted(MODELS), default=list(MODELS))
    args = parser.parse_args()
    for name in args.models:
        model = MODELS[name]
        print(f"Downloading {model}...")
        # Florence publishes both a safetensor and a PyTorch copy. ShowUI only
        # publishes PyTorch weights, so excluding *.bin there would create a
        # convincing-looking but unusable local installation.
        ignored = ["pytorch_model.bin", "*.h5", "*.msgpack"] if name == "florence" else ["*.h5", "*.msgpack"]
        path = snapshot_download(model, ignore_patterns=ignored)
        print(f"READY {model}: {path}")


if __name__ == "__main__":
    main()
