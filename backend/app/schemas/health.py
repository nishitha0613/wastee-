from typing import Optional
from pydantic import BaseModel, Field


class HealthCheckResponse(BaseModel):
    status: str = Field(..., example="ok", description="Current service health status")
    message: str = Field(
        ...,
        example="Smart Waste Management API is running",
        description="Informational status message",
    )
    model_loaded: bool = Field(default=False, description="Whether the trained ONNX model is loaded")
    model_version: Optional[str] = Field(default=None, description="Loaded classifier model version")
    model_used: Optional[str] = Field(default=None, description="Active classifier implementation")
    taxonomy_classes: int = Field(default=0, description="Number of fine-grained taxonomy classes")
    kb_items: int = Field(default=0, description="Number of items in the disposal knowledge base")
