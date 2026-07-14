from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class UnkeyKeySource(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    keyId: str
    keySpaceId: str
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class UnkeySource(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    key: UnkeyKeySource


class UnkeyPrincipal(BaseModel):
    """Verified identity forwarded by Unkey Sentinel."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    version: Literal["v1"]
    subject: str = Field(min_length=1, max_length=255)
    type: Literal["API_KEY"]
    source: UnkeySource

    @property
    def permissions(self) -> frozenset[str]:
        return frozenset(self.source.key.permissions)
