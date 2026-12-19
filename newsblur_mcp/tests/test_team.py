"""Tests for NewsBlur Team MCP tools (newsblur_mcp/tools/team.py, Step 25)."""

from unittest.mock import AsyncMock

import pytest

from newsblur_mcp.tools.team import (
    _get_team_coverage,
    _get_team_stories,
    _list_team_folders,
    _search_team_archive,
    _triage_team_story,
)


@pytest.mark.asyncio
async def test_team_mcp_tools_call_team_api_v1_endpoints():
    client = AsyncMock()
    client.get = AsyncMock(return_value={"code": 1, "folders": [{"folder_id": 7, "title": "Security"}]})
    client.post = AsyncMock(return_value={"code": 1, "story_hash": "10:abc", "triage": {"status": "done"}})

    folders = await _list_team_folders(client)
    assert folders["folders"][0]["title"] == "Security"
    client.get.assert_called_with("/team/api/v1/folders", params={})

    await _get_team_stories(client, folder_id=7, limit=200, since=1700000000)
    client.get.assert_called_with(
        "/team/api/v1/stories",
        params={"limit": 100, "folder_id": 7, "since": 1700000000},
    )

    res = await _triage_team_story(client, story_hash="10:abc", action="status", status="done")
    assert res["triage"]["status"] == "done"
    client.post.assert_called_with(
        "/team/api/v1/triage",
        data={"story_hash": "10:abc", "action": "status", "status": "done"},
    )

    await _search_team_archive(client, query="CVE", folder_id=7, limit=15)
    client.get.assert_called_with(
        "/team/api/v1/search",
        params={"q": "CVE", "limit": 15, "folder_id": 7},
    )

    await _get_team_coverage(client, team_id=42)
    client.get.assert_called_with("/team/api/v1/coverage", params={"team_id": 42})
