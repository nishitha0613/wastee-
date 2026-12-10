from typing import Optional
from pydantic import BaseModel, Field


class HealthCheckResponse(BaseModel):
    status: str = Field(..., example="ok", description="Current service health status")
    message: str = Field(
        ...,
        example="Smart Waste Management API is running",
        description="Informational status message",
    )
    model_loaded: bool = Field(default=False, description="Whether the active classification provider is ready")
    model_version: Optional[str] = Field(default=None, description="Loaded classifier model identifier")
    model_used: Optional[str] = Field(default=None, description="Active classifier display label")
    provider: str = Field(default="clip", description="Configured AI provider (clip, gemini, onnx, development)")
    provider_available: bool = Field(default=False, description="Whether the configured AI provider can serve requests")
    configured_model: Optional[str] = Field(default=None, description="Configured model name for the active provider")
    taxonomy_classes: int = Field(default=0, description="Number of fine-grained taxonomy classes")
    kb_items: int = Field(default=0, description="Number of items in the disposal knowledge base")
