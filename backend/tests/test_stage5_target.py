from types import SimpleNamespace

import pytest

from app.services.runner import RunExecutor, parse_target


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("http://mall-tiny:8080", ("mall-tiny", "8080", "http", "")),
        ("https://mysite.example", ("mysite.example", "443", "https", "")),
        (
            "https://mysite.example:8443/app/",
            ("mysite.example", "8443", "https", "/app"),
        ),
        ("HTTP://LOCALHOST:8000", ("localhost", "8000", "http", "")),
    ],
)
def test_parse_target_preserves_protocol_and_base_path(base_url, expected):
    assert parse_target(base_url) == expected


@pytest.mark.parametrize(
    "base_url",
    [
        "ftp://example.com",
        "https:///missing-host",
        "https://user:password@example.com",
        "https://example.com?token=secret",
        "https://example.com/path#section",
        "https://example.com:invalid",
    ],
)
def test_parse_target_rejects_invalid_urls(base_url):
    with pytest.raises(ValueError):
        parse_target(base_url)


def _executor(tmp_path):
    containers = SimpleNamespace(calls=[])

    def run(**kwargs):
        containers.calls.append(kwargs)
        return SimpleNamespace(id=f"container-{len(containers.calls)}")

    containers.run = run
    executor = RunExecutor()
    executor.settings = SimpleNamespace(
        data_dir=str(tmp_path),
        jmeter_image="perfpilot/jmeter:test",
        target_network="perfpilot-target",
        data_volume="perfpilot-test-data",
        victoriametrics_url="http://victoriametrics:8428",
    )
    executor._client = SimpleNamespace(containers=containers)
    return executor, containers


def test_launch_keeps_old_call_signature_and_http_default(tmp_path):
    executor, containers = _executor(tmp_path)

    container_id = executor.launch(
        "run-old", "/data/scenario.jmx", "mall-tiny", "8080", {"threads": 1}
    )

    command = containers.calls[0]["command"]
    assert container_id == "container-1"
    assert "-Jtarget_protocol=http" in command
    assert "-Jtarget_base_path=" in command


def test_launch_passes_https_and_base_path(tmp_path):
    executor, containers = _executor(tmp_path)

    executor.launch(
        "run-https",
        "/data/scenario.jmx",
        "mysite.example",
        "443",
        {"threads": 1},
        target_protocol="https",
        target_base_path="/app",
    )

    command = containers.calls[0]["command"]
    assert "-Jtarget_protocol=https" in command
    assert "-Jtarget_base_path=/app" in command
