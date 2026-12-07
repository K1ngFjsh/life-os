"""Accept Docker's forwarded traffic inside the isolated container network."""

from app.server import main


if __name__ == "__main__":
    # Compose publishes this socket on the host's loopback interface only.
    raise SystemExit(main(bind_host="0.0.0.0"))
