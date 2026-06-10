from tap.asset_inventory.service import AssetInventoryService
from tap.common.kafka.runner import run_service
from tap.logging import setup_logging
from tap.settings import Settings


def main() -> None:
    settings = Settings()
    setup_logging(settings.log_level)
    run_service(AssetInventoryService(settings))


if __name__ == "__main__":
    main()
