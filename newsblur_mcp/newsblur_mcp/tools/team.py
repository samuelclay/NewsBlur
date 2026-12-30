"""Team folder reading, triage, archive search, and coverage tools for NewsBlur MCP (Step 25).

Supports both user OAuth tokens and team-owned API keys (`nb_team_...`, not tied to any individual account)
by calling NewsBlur's `/team/api/v1/*` endpoints."""

from newsblur_mcp.client import NewsBlurClient
from newsblur_mcp.server import get_client, mcp


async def _list_team_folders(client: NewsBlurClient, team_id: int | None = None) -> dict:
    params = {"team_id": team_id} if team_id is not None else {}
    return await client.get("/team/api/v1/folders", params=params)


async def _get_team_stories(
    client: NewsBlurClient,
    team_id: int | None = None,
    folder_id: int | None = None,
    limit: int = 25,
    since: int | None = None,
) -> dict:
    params: dict = {"limit": max(1, min(100, int(limit or 25)))}
    if team_id is not None:
        params["team_id"] = team_id
    if folder_id is not None:
        params["folder_id"] = folder_id
    if since is not None:
        params["since"] = since
    return await client.get("/team/api/v1/stories", params=params)


async def _triage_team_story(
    client: NewsBlurClient,
    story_hash: str,
    action: str,
    team_id: int | None = None,
    status: str | None = None,
    comment: str | None = None,
) -> dict:
    data: dict = {"story_hash": story_hash, "action": action}
    if team_id is not None:
        data["team_id"] = team_id
    if status is not None:
        data["status"] = status
    if comment is not None:
        data["comment"] = comment
    return await client.post("/team/api/v1/triage", data=data)


async def _search_team_archive(
    client: NewsBlurClient,
    query: str,
    team_id: int | None = None,
    folder_id: int | None = None,
    limit: int = 25,
) -> dict:
    params: dict = {"q": query, "limit": max(1, min(100, int(limit or 25)))}
    if team_id is not None:
        params["team_id"] = team_id
    if folder_id is not None:
        params["folder_id"] = folder_id
    return await client.get("/team/api/v1/search", params=params)


async def _get_team_coverage(client: NewsBlurClient, team_id: int | None = None) -> dict:
    params = {"team_id": team_id} if team_id is not None else {}
    return await client.get("/team/api/v1/coverage", params=params)


@mcp.tool()
async def newsblur_list_team_folders(team_id: int | None = None) -> dict:
    """List the team folders accessible to this Team API key or signed-in teammate.

    Args:
        team_id: Optional team ID (omit when authenticating with a Team API key `nb_team_...`).
    """
    client = get_client()
    try:
        return await _list_team_folders(client, team_id=team_id)
    finally:
        await client.close()


@mcp.tool()
async def newsblur_get_team_stories(
    team_id: int | None = None,
    folder_id: int | None = None,
    limit: int = 25,
    since: int | None = None,
) -> dict:
    """Fetch recent stories from team folders along with each story's team triage state.

    Args:
        team_id: Optional team ID (omit when authenticating with a Team API key).
        folder_id: Optional team folder ID to filter stories.
        limit: Maximum number of stories to return (1-100, default 25).
        since: Optional Unix timestamp; return only stories published at or after this time.
    """
    client = get_client()
    try:
        return await _get_team_stories(client, team_id=team_id, folder_id=folder_id, limit=limit, since=since)
    finally:
        await client.close()


@mcp.tool()
async def newsblur_triage_team_story(
    story_hash: str,
    action: str,
    team_id: int | None = None,
    status: str | None = None,
    comment: str | None = None,
) -> dict:
    """Triage a story in a team folder (claim, release, set status, mark must-read, or post a team comment).

    Args:
        story_hash: NewsBlur story hash (e.g. "12345:abc123").
        action: One of "status", "must_read", "clear_must_read", "claim", "release", or "comment".
        team_id: Optional team ID (omit when authenticating with a Team API key).
        status: Required when action="status": "new", "in_review", "done", or "ignored".
        comment: Required when action="comment": comment text to add to the story.
    """
    client = get_client()
    try:
        return await _triage_team_story(
            client,
            story_hash=story_hash,
            action=action,
            team_id=team_id,
            status=status,
            comment=comment,
        )
    finally:
        await client.close()


@mcp.tool()
async def newsblur_search_team_archive(
    query: str,
    team_id: int | None = None,
    folder_id: int | None = None,
    limit: int = 25,
) -> dict:
    """Search across all stories and media transcripts in the team's folders.

    Args:
        query: Search phrase or keywords.
        team_id: Optional team ID (omit when authenticating with a Team API key).
        folder_id: Optional team folder ID to restrict search.
        limit: Maximum results (1-100, default 25).
    """
    client = get_client()
    try:
        return await _search_team_archive(client, query=query, team_id=team_id, folder_id=folder_id, limit=limit)
    finally:
        await client.close()


@mcp.tool()
async def newsblur_get_team_coverage(team_id: int | None = None) -> dict:
    """Inspect which teammates are currently on duty across the team's scheduled folders.

    Args:
        team_id: Optional team ID (omit when authenticating with a Team API key).
    """
    client = get_client()
    try:
        return await _get_team_coverage(client, team_id=team_id)
    finally:
        await client.close()
