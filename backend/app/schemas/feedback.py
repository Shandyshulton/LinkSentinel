from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeedbackLabel = Literal["false_positive", "false_negative"]


class FeedbackRequest(BaseModel):
    """Body umpan balik pengguna atas satu hasil pemindaian."""

    reported_label: FeedbackLabel = Field(
        ...,
        description=(
            "false_positive: sistem menilai berisiko padahal seharusnya aman. "
            "false_negative: sistem menilai aman padahal seharusnya berbahaya."
        ),
    )
    notes: str | None = Field(default=None, max_length=200)


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scan_id: int
    normalized_url: str
    predicted_risk_level: str
    reported_label: FeedbackLabel
    notes: str | None
    created_at: datetime
