import argparse

from tap.aggregator.service import AggregatorService
from tap.common.kafka.runner import run_service
from tap.logging import setup_logging
from tap.settings import Settings

WINDOW_SIZES = {"10s": 10, "60s": 60, "1h": 3600}


def main() -> None:
    parser = argparse.ArgumentParser(description="Оконный агрегатор фичей")
    parser.add_argument("--window", choices=WINDOW_SIZES, required=True)
    args = parser.parse_args()
    settings = Settings()
    setup_logging(settings.log_level)
    run_service(AggregatorService(settings, WINDOW_SIZES[args.window]))


if __name__ == "__main__":
    main()
