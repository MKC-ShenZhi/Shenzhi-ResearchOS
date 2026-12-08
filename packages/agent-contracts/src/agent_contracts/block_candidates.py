"""Internal tool evidence for optional blocks; never a Web message payload."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BlockCandidate(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)

    id: str = Field(min_length=1, pattern=r'^[A-Za-z0-9_.:-]+$')
    kind: str = Field(min_length=1, pattern=r'^[a-z][a-z0-9_]*$')
    key: str = Field(min_length=1, pattern=r'\S')
    title: str = Field(min_length=1, pattern=r'\S')
    data: dict[str, Any]
