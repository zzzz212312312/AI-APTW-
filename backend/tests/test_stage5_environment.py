from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.api import environments
from app.api.environments import check_environment


class _Db:
    def __init__(self, environment):
        self.environment = environment

    def get(self, _model, environment_id):
        if self.environment and self.environment.id == environment_id:
            return self.environment
        return None


def _environment(base_url="https://mysite.example/app"):
    return SimpleNamespace(id=7, base_url=base_url)


def _install_stream(monkeypatch, status=200, error=None):
    calls = []

    class Response:
        def __init__(self):
            self.status_code = status

        def __enter__(self):
            if error is not None:
                raise error
            return self

        def __exit__(self, *_args):
            return None

    def stream(*args, **kwargs):
        calls.append((args, kwargs))
        return Response()

    monkeypatch.setattr(environments.httpx, "stream", stream)
    return calls


@pytest.mark.parametrize("status", [200, 302, 401, 500])
def test_environment_check_reports_real_http_status(monkeypatch, status):
    calls = _install_stream(monkeypatch, status=status)

    result = check_environment(7, _Db(_environment()))["data"]

    assert result["reachable"] is True
    assert result["status"] == status
    assert isinstance(result["latency_ms"], int)
    if status == 200:
        assert result["warning"] is None
    else:
        assert result["warning"]
    args, kwargs = calls[0]
    assert args == ("GET", "https://mysite.example/app")
    assert kwargs["timeout"] == 10
    assert kwargs["follow_redirects"] is False


@pytest.mark.parametrize(
    ("error", "message_part"),
    [
        (httpx.TimeoutException("timeout"), "超时"),
        (httpx.ConnectError("connect"), "DNS"),
    ],
)
def test_environment_check_reports_network_errors(monkeypatch, error, message_part):
    _install_stream(monkeypatch, error=error)

    result = check_environment(7, _Db(_environment()))["data"]

    assert result["reachable"] is False
    assert result["status"] is None
    assert message_part in result["warning"]


def test_environment_check_rejects_invalid_url_before_http(monkeypatch):
    calls = _install_stream(monkeypatch)

    result = check_environment(
        7, _Db(_environment("file:///etc/passwd"))
    )["data"]

    assert result["reachable"] is False
    assert "http/https" in result["warning"]
    assert calls == []


def test_environment_check_returns_404_for_missing_environment():
    with pytest.raises(HTTPException) as error:
        check_environment(999, _Db(None))
    assert error.value.status_code == 404
