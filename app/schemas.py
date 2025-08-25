from pydantic import BaseModel, AnyHttpUrl, Field
from typing import Optional
from datetime import datetime

class ShortenRequest(BaseModel):
    long_url: AnyHttpUrl
    custom_alias: Optional[str] = Field(default=None, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    ttl_seconds: Optional[int] = Field(default=None, ge=60, le=60*60*24*365)  # 1 min to 1 year

class ShortenResponse(BaseModel):
    code: str
    short_url: str

class URLInfo(BaseModel):
    code: str
    long_url: AnyHttpUrl
    created_at: datetime
    expires_at: Optional[datetime]
    click_count: int
    last_accessed_at: Optional[datetime]
