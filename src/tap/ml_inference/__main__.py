from tap.common.kafka.runner import run_service
from tap.logging import setup_logging
from tap.ml_inference.service import MLInferenceService
from tap.settings import Settings


def main() -> None:
    settings = Settings()
    setup_logging(settings.log_level)
    run_service(MLInferenceService(settings))


if __name__ == "__main__":
    main()
