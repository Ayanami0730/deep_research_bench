import json
from unittest.mock import Mock

import pytest
import requests

from utils import api
from utils.scrape import scrape


URL = "https://example.org/页面"


def response(status, payload):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode("utf-8")
    return result


def test_scrape_with_monid_key_only(monkeypatch):
    monkeypatch.setenv("MONID_API_KEY", "test-key")
    monkeypatch.delenv("JINA_API_KEY", raising=False)
    monkeypatch.setattr(api, "_jina_tool", None)
    post = Mock(return_value=response(200, {
        "status": "COMPLETED",
        "output": {
            "url": URL,
            "title": "Title",
            "description": "Description",
            "content": "# Page",
        },
    }))
    monkeypatch.setattr(api.requests, "post", post)
    get = Mock(side_effect=AssertionError("Unexpected GET"))
    monkeypatch.setattr(api.requests, "get", get)

    assert scrape(URL) == {
        "url": URL,
        "url_content": "Title\n\nDescription\n\n# Page",
    }
    post.assert_called_once()
    assert post.call_args.args == ("https://api.monid.ai/v1/run",)
    assert post.call_args.kwargs["headers"] == {
        "Authorization": "Bearer test-key",
        "Content-Type": "application/json; charset=utf-8",
    }
    data = post.call_args.kwargs["data"]
    assert URL.encode("utf-8") in data
    assert json.loads(data) == {
        "provider": "litescrape",
        "endpoint": "/web/fetch",
        "input": {"body": {
            "url": URL,
            "respond_with": "content",
            "token_budget": 64000,
        }},
    }
    get.assert_not_called()


@pytest.mark.parametrize("use_monid", [False, True])
def test_scrape_provider_error(monkeypatch, use_monid):
    monkeypatch.setattr(api, "_jina_tool", None)
    monkeypatch.delenv("MONID_API_KEY", raising=False)
    monkeypatch.setenv("JINA_API_KEY", "test-jina-key")
    get = Mock(return_value=response(404, {}))
    monkeypatch.setattr(api.requests, "get", get)
    if use_monid:
        monkeypatch.setenv("MONID_API_KEY", "test-key")
    post = Mock(return_value=response(200, {
        "status": "COMPLETED",
        "providerResponse": {"httpStatus": 404, "error": "Page not found"},
    }))
    monkeypatch.setattr(api.requests, "post", post)

    assert api.scrape_url(URL) == {
        "url": URL,
        "content": "",
        "error": f"Jina AI Reader Failed for {URL}: 404",
    }
    if use_monid:
        post.assert_called_once()
        get.assert_not_called()
    else:
        get.assert_called_once()
        post.assert_not_called()


def test_scrape_defaults_to_jina_reader(monkeypatch):
    monkeypatch.delenv("MONID_API_KEY", raising=False)
    monkeypatch.setenv("JINA_API_KEY", "test-jina-key")
    monkeypatch.setattr(api, "_jina_tool", None)
    post = Mock(side_effect=AssertionError("Unexpected POST"))
    monkeypatch.setattr(api.requests, "post", post)
    get = Mock(return_value=response(200, {"data": {
        "url": URL,
        "title": "Title",
        "description": "Description",
        "content": "# Page",
        "publishedTime": "2026-01-01",
    }}))
    monkeypatch.setattr(api.requests, "get", get)

    assert api.scrape_url(URL) == {
        "url": URL,
        "title": "Title",
        "description": "Description",
        "content": "# Page",
        "publish_time": "2026-01-01",
    }
    get.assert_called_once_with(f"https://r.jina.ai/{URL}", headers={
        "Accept": "application/json",
        "Authorization": "test-jina-key",
        "X-Timeout": "60000",
        "X-With-Generated-Alt": "true",
    })
    post.assert_not_called()


def test_scrape_polls_monid_run(monkeypatch):
    monkeypatch.setenv("MONID_API_KEY", "test-key")
    monkeypatch.setattr(api.time, "sleep", Mock())
    monkeypatch.setattr(api.requests, "post", Mock(
        return_value=response(202, {"runId": "test-run"})
    ))
    get = Mock(side_effect=[
        response(200, {"status": "RUNNING"}),
        response(200, {"status": "COMPLETED", "output": {"content": "# Page"}}),
    ])
    monkeypatch.setattr(api.requests, "get", get)

    assert api.scrape_url(URL)["content"] == "# Page"
    assert [call.args for call in get.call_args_list] == [
        ("https://api.monid.ai/v1/runs/test-run",),
        ("https://api.monid.ai/v1/runs/test-run",),
    ]
