"""Load Admin display metadata from the bundled static snapshot."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.core.errors import BusinessError
from app.schemas.model_metadata import (
    ModelMetadata,
    ModelMetadataCatalogResponse,
)

METADATA_PATH = Path(__file__).resolve().parents[1] / 'data' / 'model_metadata.json'


def load_snapshot_entries() -> dict[str, ModelMetadata]:
    try:
        return TypeAdapter(dict[str, ModelMetadata]).validate_python(
            json.loads(METADATA_PATH.read_text(encoding='utf-8'))
        )
    except (OSError, ValueError, ValidationError):
        raise BusinessError(10002, '模型展示资料暂不可用', 503) from None


def get_model_metadata(model_id: str) -> ModelMetadata:
    return load_snapshot_entries().get(model_id, ModelMetadata())


def get_model_metadata_catalog() -> ModelMetadataCatalogResponse:
    return ModelMetadataCatalogResponse(items=load_snapshot_entries())
