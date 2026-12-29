"""Tests for intelligence classifier tools."""

from urllib.parse import parse_qs

import httpx
import pytest
import respx

from newsblur_mcp.client import NewsBlurClient
from newsblur_mcp.tools import classifiers


@pytest.mark.asyncio
class Test_classifiers:
    @respx.mock
    async def test_train_classifier_posts_repeated_form_fields(self, monkeypatch):
        """Uses the real HTTP client, since a fake one accepts bodies that httpx's AsyncClient rejects."""
        save = respx.post("https://newsblur.test/classifier/save").mock(
            return_value=httpx.Response(200, json={"code": 0})
        )
        monkeypatch.setattr(
            classifiers,
            "get_client",
            lambda: NewsBlurClient("token", base_url="https://newsblur.test", is_archive=True),
        )
        monkeypatch.setitem(
            classifiers.newsblur_train_classifier.__globals__, "log_request", lambda *args: None
        )

        result = await classifiers.newsblur_train_classifier(
            feed_id=42,
            like_title=["python", "rust & go"],
            super_dislike_tag=["deals"],
            dislike_author=[],
            dislike_feed=True,
        )

        assert result == {"code": 0, "message": "Classifier updated"}
        assert parse_qs(save.calls.last.request.content.decode(), keep_blank_values=True) == {
            "feed_id": ["42"],
            "like_title": ["python", "rust & go"],
            "super_dislike_tag": ["deals"],
            "dislike_feed": ["42"],
        }
