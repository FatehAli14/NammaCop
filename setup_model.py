"""Offline OpenVINO GenAI model setup helper for Namma Cop: Junction Duty.

Downloads pre-quantized INT4 OpenVINO IR weights (`OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov`)
into `./models/Qwen2.5-1.5B-Instruct-int4-ov` via `huggingface_hub.snapshot_download`
so `ai_engine.py` can execute 100% offline on the 12th Gen Intel Core i5-12450HX
CPU (`device="CPU"`, AVX2/VNNI) while keeping the RTX 3050 6GB free for 1080p
3D rendering.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


DEFAULT_MODEL_ID = "OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov"
DEFAULT_OUTPUT_DIR = "./models/Qwen2.5-1.5B-Instruct-int4-ov"


def download_openvino_model(model_id: str, output_dir: Path) -> Path:
    """Download pre-quantized OpenVINO IR weights using huggingface_hub."""
    from huggingface_hub import snapshot_download

    output_dir.mkdir(parents=True, exist_ok=True)
    local_path = snapshot_download(
        repo_id=model_id,
        local_dir=str(output_dir),
    )
    return Path(local_path)


def print_intel_i5_instructions(output_dir: Path, model_id: str) -> None:
    """Print verification and split-compute execution instructions for i5-12450HX."""
    print("\n" + "=" * 74)
    print("Intel Core i5-12450HX Offline Verification Instructions")
    print("=" * 74)
    print(f"Model Repo       : {model_id}")
    print(f"Model Directory  : {output_dir.resolve()}")
    print("Runtime          : openvino_genai.LLMPipeline(model_dir, device='CPU')")
    print("Split-Compute    : 12th Gen Intel Core i5-12450HX CPU (AVX2/VNNI) runs")
    print("                   local LLM inference asynchronously via ThreadPoolExecutor")
    print("                   while NVIDIA RTX 3050 6GB stays free for 1080p 3D.")
    print("                   ('AUTO' device is also supported via device='AUTO'.)")
    print("Offline Mode     : 100% offline at runtime — zero cloud API calls.")
    print("\nQuick verification command:")
    print(
        '  python -c "from ai_engine import CommuterAIEngine; '
        "e = CommuterAIEngine(); "
        "print(e.backend_label, e.device, e.using_openvino, "
        "e.respond('Ramesh (Auto Driver)', 'Red light jump', 65, 'Sir please pull over calmly'))\""
    )
    print("=" * 74 + "\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Download OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov for 100% offline "
            "Intel OpenVINO GenAI inference in Namma Cop: Junction Duty."
        )
    )
    parser.add_argument(
        "--model-id",
        default=DEFAULT_MODEL_ID,
        help=f"Hugging Face OpenVINO IR repository ID (default: {DEFAULT_MODEL_ID})",
    )
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Target directory for OpenVINO IR files (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the snapshot_download target and Intel i5-12450HX instructions without downloading.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = Path(args.output_dir)

    print("Namma Cop: Junction Duty — Offline OpenVINO INT4 Model Setup")
    print(f"Model ID   : {args.model_id}")
    print(f"Output Dir : {output_dir}")
    print(
        "Method     : huggingface_hub.snapshot_download("
        f'"{args.model_id}", local_dir="{output_dir}")'
    )

    if args.dry_run:
        print("\n[DRY RUN] Skipping Hugging Face snapshot_download.")
        print_intel_i5_instructions(output_dir, args.model_id)
        return 0

    try:
        import huggingface_hub  # noqa: F401
    except ImportError:
        print(
            "\nERROR: `huggingface_hub` is not installed in the current Python environment.\n"
            "Install dependencies with:\n"
            "  pip install huggingface_hub openvino openvino-genai\n"
            "Or run with `--dry-run` to inspect setup details.",
            file=sys.stderr,
        )
        return 1

    print("\nDownloading pre-quantized INT4 OpenVINO IR weights (one-time setup)...")
    try:
        downloaded_path = download_openvino_model(args.model_id, output_dir)
    except Exception as exc:
        print(f"\nERROR: snapshot_download failed: {exc}", file=sys.stderr)
        return 1

    xml_files = list(downloaded_path.glob("*.xml"))
    if not xml_files:
        print(
            f"\nWARNING: Download finished, but no OpenVINO .xml files were found in {downloaded_path}.",
            file=sys.stderr,
        )
        return 1

    print(f"\nSUCCESS: Downloaded OpenVINO IR weights to {downloaded_path.resolve()}")
    print_intel_i5_instructions(downloaded_path, args.model_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
