"""The `techvault` command used by ops/compose.production.template.yaml: serve, worker, migrate.

All three read TECHVAULT_CONFIG_FILE: serve and worker the application config, migrate the migrator config.
"""

import argparse
import logging
from collections.abc import Sequence

log = logging.getLogger("techvault")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="techvault")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    commands.add_parser("worker", help="run the background worker")
    commands.add_parser("migrate", help="apply pending database migrations (run as the migration role)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.logsafe import install_log_redaction, install_process_hooks

    install_log_redaction()  # API, worker and migrations alike: no exception text in any log (S-M7)
    install_process_hooks()
    if args.command == "serve":
        import uvicorn

        uvicorn.run("app.main:create_app", factory=True, host=args.host, port=args.port, server_header=False)
        return 0
    if args.command == "migrate":
        from app import migrate
        from app.config import load_migrator_config

        url = load_migrator_config().database_url
        migrate.upgrade(url)
        log.info("database schema at revision %s", migrate.current(url))
        return 0
    from app import converting, extracting, fetching, imaging, markdowning, metadata, structuring
    from app.ai import probe, suggest
    from app.config import load_app_config
    from app.pipeline import FETCH, HANDLERS, INTENT, METADATA
    from app.worker import run

    config = load_app_config()  # a configuration error ends the process here, as it does for serve and migrate
    handlers = {
        **HANDLERS,
        probe.AI_PROBE: probe.handler(config),
        INTENT: suggest.handler(config),
        FETCH: fetching.handler(config),
        extracting.EXTRACT: extracting.handler(config),
        METADATA: metadata.handler(config),
        structuring.STRUCTURE: structuring.handler(config),
        markdowning.MARKDOWN: markdowning.handler(config),
        imaging.IMAGES: imaging.handler(config),
        converting.CONVERT: converting.handler(config),
    }
    return run(handlers, database_url=config.database_url)


if __name__ == "__main__":
    raise SystemExit(main())
