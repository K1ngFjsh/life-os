"""Run a local demo or a persistent single-owner LIFE-OS instance."""
from __future__ import annotations

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from app.instance import InstanceError, open_instance


def main(argv: list[str] | None = None, *, bind_host: str = "127.0.0.1") -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run an isolated fictional demo.")
    demo.add_argument("--subscriptions", action="store_true", help="Preview subscriptions in a temporary demo.")
    private = commands.add_parser("serve", help="Run a persistent single-owner instance.")
    private.add_argument("--public-origin", help="Public HTTPS origin served by your local reverse proxy.")
    for command in (demo, private):
        command.add_argument("--port", type=int, default=8000)
        command.add_argument("--data-dir", type=Path, required=command is private)
    args = parser.parse_args(argv)
    subscriptions = getattr(args, "subscriptions", False)
    if subscriptions and args.data_dir is not None:
        parser.error("--subscriptions requires a temporary demo without --data-dir.")
    with ExitStack() as stack:
        directory = args.data_dir
        if directory is None:
            directory = Path(stack.enter_context(TemporaryDirectory(prefix="life-os-demo-"))).resolve()
        try:
            instance = open_instance(directory, "demo" if args.command == "demo" else "private",
                                     port=args.port, public_origin=getattr(args, "public_origin", None))
        except (OSError, InstanceError) as error:
            print(f"Cannot open instance: {error}", file=sys.stderr)
            return 2
        from app.accounts import owner_exists
        from app.main import create_app
        import uvicorn

        application = create_app(instance, subscriptions_demo=subscriptions)
        print(f"LIFE-OS {instance.mode}: {instance.url}", flush=True)
        if instance.mode == "private" and not owner_exists(instance) and instance.claim_file.is_file():
            print(f"Local one-time setup key file: {instance.claim_file}", flush=True)
        uvicorn.run(application, host=bind_host, port=args.port, workers=1,
                    proxy_headers=bool(instance.public_origin), forwarded_allow_ips="127.0.0.1", server_header=False, access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
