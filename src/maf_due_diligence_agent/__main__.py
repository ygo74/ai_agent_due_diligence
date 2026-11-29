import logging
import os

import uvicorn

from .config import Settings


def main() -> None:
    settings = Settings()
    if settings.debug:
        os.environ["ENABLE_INSTRUMENTATION"] = "true"
        os.environ["ENABLE_SENSITIVE_DATA"] = "false"
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            force=True,
        )
        logging.getLogger("a2a.utils.telemetry").setLevel(logging.INFO)
        uvicorn.run(
            "maf_due_diligence_agent.bootstrap.application:create_app",
            host=settings.host,
            port=settings.port,
            factory=True,
            access_log=True,
            log_level="debug",
            log_config=None,
        )
        return

    uvicorn.run(
        "maf_due_diligence_agent.bootstrap.application:create_app",
        host=settings.host,
        port=settings.port,
        factory=True,
    )


if __name__ == "__main__":
    main()
