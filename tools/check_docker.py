"""Exercise both Compose services in a disposable project with synthetic records."""

import re
import secrets
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "lifeos-smoke-" + secrets.token_hex(6)
DEMO = "http://127.0.0.1:8000"
PRIVATE = "http://127.0.0.1:8001"


def compose(*args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", "-p", PROJECT, *args], cwd=ROOT, check=True,
        stdout=subprocess.PIPE if capture else None, text=True,
    )
    return result.stdout.strip() if capture else ""


def browser():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor())


def page(client, url):
    with client.open(url, timeout=10) as response:
        return response.read().decode()


def post(client, origin, source, destination, **fields):
    html = page(client, origin + source)
    token = re.search(r'name="csrf" value="([^"]+)"', html)
    assert token, "Missing form token"
    body = urlencode({"csrf": token.group(1), **fields}).encode()
    request = Request(origin + destination, data=body, headers={"Origin": origin})
    return page(client, request)


def expect_rejection(client, request, status):
    try:
        page(client, request)
    except HTTPError as error:
        assert error.code == status, (error.code, status)
    else:
        raise AssertionError(f"Expected HTTP {status}")


def check():
    compose("up", "--build", "--wait", "demo", "private")
    for service, port in (("demo", "8000"), ("private", "8001")):
        assert compose("port", service, port, capture=True) == "127.0.0.1:" + port
        assert compose("exec", "-T", service, "id", "-u", capture=True) != "0"

    demo = browser()
    assert "折云小馆" in page(demo, DEMO + "/dining")
    expect_rejection(demo, Request(DEMO, headers={"Host": "foreign.example.test"}), 400)
    expect_rejection(demo, Request(DEMO + "/dining/restaurants", data=b"name=demo",
                                   headers={"Origin": DEMO}), 403)
    assert "Demo cafe" in post(demo, DEMO, "/dining", "/dining/restaurants", name="Demo cafe")

    private = browser()
    with private.open(PRIVATE, timeout=10) as response:
        assert response.url == PRIVATE + "/setup"
    claim = compose("exec", "-T", "private", "cat", "/data/instance/setup-key.txt", capture=True)
    assert claim and claim not in compose("logs", "private", capture=True)
    credentials = {"username": "test-owner", "password": secrets.token_urlsafe(24)}
    post(private, PRIVATE, "/setup", "/setup", claim=claim, **credentials)
    compose("exec", "-T", "private", "test", "!", "-e", "/data/instance/setup-key.txt")
    empty = page(private, PRIVATE + "/dining")
    assert "折云小馆" not in empty and "Demo cafe" not in empty
    assert "Private cafe" in post(private, PRIVATE, "/dining", "/dining/restaurants", name="Private cafe")
    assert "Private cafe" not in page(demo, DEMO + "/dining")

    compose("up", "--wait", "--no-build", "--force-recreate", "demo", "private")
    demo_page = page(browser(), DEMO + "/dining")
    assert "折云小馆" in demo_page and "Demo cafe" not in demo_page
    returning = browser()
    with returning.open(PRIVATE, timeout=10) as response:
        assert response.url == PRIVATE + "/login"
    post(returning, PRIVATE, "/login", "/login", **credentials)
    assert "Private cafe" in page(returning, PRIVATE + "/dining")
    print("PASS: local ports, non-root users, form protection, isolated storage and restart")


if __name__ == "__main__":
    try:
        check()
    finally:
        # Only this run's randomly named project and volume are removed.
        compose("--profile", "private", "down", "--volumes")
