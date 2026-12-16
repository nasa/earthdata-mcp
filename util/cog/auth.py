"""Authenticated httpx client for DAAC-hosted COG range reads."""

import httpx


def make_authed_client(token: str) -> httpx.Client:
    """Return an httpx.Client that forwards the EDL Bearer token across redirects.

    HLS URLs redirect from urs.earthdata.nasa.gov to data.lpdaac.earthdatacloud.nasa.gov.
    httpx preserves custom headers across redirects by default, which is correct here.
    """
    return httpx.Client(
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=True,
        timeout=30.0,
    )
