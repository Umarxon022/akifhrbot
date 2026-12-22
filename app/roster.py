"""Owner-only initial roster with historical statements, in integer tiyin."""
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class Statement(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)
    name: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=120)
    position: str = Field(min_length=1, max_length=120)
    phone: str = Field(max_length=100)
    earned: int = Field(ge=0, le=10**14)
    advance: int = Field(ge=0, le=10**14)
    balance: int
    source: str = Field(min_length=1, max_length=120)
    day: str = Field(max_length=500)
    night: str = Field(max_length=500)
    doctor: Optional[dict[str, int]] = None


class Roster(BaseModel):
    model_config = ConfigDict(extra='forbid')
    period: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    rows: list[Statement] = Field(min_length=1, max_length=500)
