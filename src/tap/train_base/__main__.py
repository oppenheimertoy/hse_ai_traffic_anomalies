import argparse
import tempfile
from pathlib import Path

from tap.logging import get_logger, setup_logging
from tap.ml.registry import base_model_name, register_bundle
from tap.settings import Settings
from tap.train_base.train import load_dataset, train_base_bundle

log = get_logger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Обучение base-бандла (FT-Transformer + PatchTST backbones)",
    )
    parser.add_argument("--data", type=Path, required=True, help="parquet/csv")
    parser.add_argument("--label-col", default="label")
    parser.add_argument(
        "--window-label",
        required=True,
        choices=["10s", "60s", "1h"],
    )
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--val-frac", type=float, default=0.2)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="куда сохранить бандл",
    )
    parser.add_argument(
        "--no-register",
        action="store_true",
        help="не регистрировать в MLflow (только локальный бандл)",
    )
    args = parser.parse_args()

    settings = Settings()
    setup_logging(settings.log_level)

    output = args.output or Path(tempfile.mkdtemp(prefix="tap-base-"))
    df = load_dataset(args.data)
    log.info("dataset_loaded", rows=len(df), path=str(args.data))
    metrics = train_base_bundle(
        df,
        label_col=args.label_col,
        window_label=args.window_label,
        output=output,
        seq_len=settings.ml_seq_len,
        epochs=args.epochs,
        batch_size=args.batch_size,
        val_frac=args.val_frac,
    )
    log.info("base_bundle_saved", output=str(output), **metrics)

    if not args.no_register:
        version = register_bundle(
            settings,
            experiment="tap-train-base",
            model_name=base_model_name(args.window_label),
            bundle_dir=output,
            params={"epochs": args.epochs, "rows": len(df)},
            metrics=metrics,
        )
        log.info(
            "base_registered",
            model=base_model_name(args.window_label),
            version=version,
        )


if __name__ == "__main__":
    main()
