import re
from typing import Annotated

from fastapi import Header, HTTPException, Response

from app import storage
from app.bugs import FILES

RangeHeader = Annotated[str | None, Header(alias="Range")]


def serve(folder: str, name: str, part: str | None) -> Response:
    """A screenshot or video of a test."""
    if name not in FILES:
        raise HTTPException(404, "File not found.")
    try:
        data = storage.get(folder + name)
    except storage.NotFound:
        raise HTTPException(404, "File not found.") from None
    headers = {
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
    }
    # Browsers ask for parts of a video, and Safari plays nothing without them.
    if (wanted := re.fullmatch(r"bytes=(\d+)-(\d*)", part or "")) and int(wanted[1]) < len(data):
        first, last = int(wanted[1]), min(int(wanted[2] or len(data)), len(data) - 1)
        headers["Content-Range"] = f"bytes {first}-{last}/{len(data)}"
        return Response(data[first : last + 1], 206, headers, FILES[name])
    return Response(data, media_type=FILES[name], headers=headers)
