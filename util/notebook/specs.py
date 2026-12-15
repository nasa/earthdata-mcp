"""NotebookSpec — validated inputs for a generated notebook.

Specs arrive from the LLM (tool call) and from public URLs (/notebook/<token>/...),
and their values are written into Python code, so every field is constrained.
"""

from __future__ import annotations

import base64
import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

_ConceptId = Annotated[str, StringConstraints(pattern=r"^C\d+-[A-Za-z0-9_]+$")]
_Date = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}(T[0-9:.]+Z?)?$")]
_Label = Annotated[str, StringConstraints(pattern=r"^[^\r\n]*$", max_length=200)]
_HttpsUrl = Annotated[str, StringConstraints(pattern=r"^https://\S+$", max_length=2000)]


class NotebookSpec(BaseModel):
    """Everything needed to generate an earthaccess notebook."""

    model_config = ConfigDict(extra="forbid")

    collection_ids: list[_ConceptId] = Field(min_length=1, max_length=20)
    temporal_start: _Date | None = None
    temporal_end: _Date | None = None
    bounding_box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    short_names: list[_Label] | None = Field(default=None, max_length=20)
    cloud_hosted: bool | None = None
    harmony_download_urls: list[_HttpsUrl] | None = Field(default=None, max_length=20)
    notebook_title: _Label | None = None

    def effective_title(self) -> str:
        """Return the notebook title, falling back to a sensible default."""
        return self.notebook_title or "NASA Earthdata Exploration Notebook"

    def suggested_filename(self) -> str:
        """Return a .ipynb filename based on the first collection ID."""
        return f"{self.collection_ids[0]}.ipynb"

    def to_token(self) -> str:
        """Encode as a URL-safe token (inputs are public, nothing secret)."""
        raw = json.dumps(self.model_dump(exclude_none=True), separators=(",", ":"))
        return base64.urlsafe_b64encode(raw.encode()).rstrip(b"=").decode()

    @classmethod
    def from_token(cls, token: str) -> NotebookSpec:
        """Decode and validate a token from to_token(). Raises ValueError if invalid."""
        padded = token + "=" * (-len(token) % 4)
        return cls.model_validate_json(base64.urlsafe_b64decode(padded))
