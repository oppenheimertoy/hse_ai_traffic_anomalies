import argparse

from tap.common.kafka.runner import run_service
from tap.logging import get_logger, setup_logging
from tap.settings import Settings

log = get_logger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Retrain Orchestrator (drift + cron) или разовый ретрен",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="синхронный ретрен одного тенанта без Kafka",
    )
    parser.add_argument("--tenant", default=None)
    parser.add_argument("--window", default="60s", choices=["10s", "60s", "1h"])
    args = parser.parse_args()

    settings = Settings()
    setup_logging(settings.log_level)

    if args.once:
        if not args.tenant:
            parser.error("--once требует --tenant")
        from tap.retrain.train_tenant import retrain_tenant_sync

        summary = retrain_tenant_sync(
            settings,
            args.tenant,
            args.window,
            trigger="manual",
        )
        log.info("retrain_once_finished", **summary)
        return

    from tap.retrain.orchestrator import RetrainOrchestrator

    run_service(RetrainOrchestrator(settings))


if __name__ == "__main__":
    main()
