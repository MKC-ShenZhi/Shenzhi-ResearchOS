"""Workspace-only image evidence and bounded model previews; no network fetches."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError

from agent_app.extensions.workspace import Workspace
from agent_app.errors import BusinessError

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
IMAGE_MIME = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp', 'GIF': 'image/gif'}


def image_resource_path(url: str, session_id: str | None) -> str:
    """Accept only this session's generated cached-image asset URLs."""
    if not isinstance(url, str):
        raise ValueError('image URL missing')
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or parts.fragment:
        raise ValueError('image must be a local cached asset')
    prefix = f'/api/v2/agent/assets/{session_id}/images/'
    if session_id and parts.path.startswith(prefix) and not parts.query:
        relative = 'images/' + parts.path[len(prefix):]
    elif not session_id and parts.path == '/api/v2/agent/session/_/file':
        query = parse_qs(parts.query, keep_blank_values=True)
        if set(query) != {'path'} or len(query['path']) != 1:
            raise ValueError('invalid image file query')
        relative = query['path'][0]
    else:
        raise ValueError('image belongs to another session')
    if not re.fullmatch(r'images/image-[a-f0-9]{12}\.(?:png|jpg|jpeg|webp|gif)', relative):
        raise ValueError('not a generated image cache file')
    return relative


def image_mime(data: bytes) -> str:
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError('image exceeds byte limit')
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in IMAGE_MIME or image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError('unsupported image or excessive pixels')
            mime = IMAGE_MIME[image.format]
            image.verify()
            return mime
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError('invalid image') from exc


def read_candidate_image(root: Path | None, item: dict) -> bytes:
    if root is None:
        raise ValueError('workspace unavailable')
    relative = item.get('resource_path')
    if not isinstance(relative, str) or not re.fullmatch(r'images/image-[a-f0-9]{12}\.(?:png|jpg|jpeg|webp|gif)', relative):
        raise ValueError('invalid image resource path')
    try:
        target = Workspace(root).resolve(relative)
    except BusinessError as exc:
        raise ValueError('image outside workspace') from exc
    with target.open('rb') as source:
        data = source.read(MAX_IMAGE_BYTES + 1)
    if hashlib.sha256(data).hexdigest() != item.get('sha256') or image_mime(data) != item.get('media_type'):
        raise ValueError('image resource changed')
    return data


def image_observation(root: Path | None, item: dict, identifier: str, max_chars: int,
                      *, session_id: str | None = None) -> list[dict]:
    if max_chars < 2_000:
        return []
    if image_resource_path(item.get('image_url'), session_id) != item.get('resource_path'):
        raise ValueError('image URL does not match cached resource')
    data = read_candidate_image(root, item)
    label = {'type': 'text', 'text': json.dumps({
        'candidate_id': identifier, 'title': item.get('title'),
        'source_url': item.get('source_url'), 'image_url': item.get('image_url'),
    }, ensure_ascii=False)}
    with Image.open(io.BytesIO(data)) as original:
        image = ImageOps.exif_transpose(original).convert('RGBA')
        background = Image.new('RGB', image.size, 'white')
        background.paste(image, mask=image.getchannel('A'))
    for side in (1024, 768, 512, 384, 256):
        preview = background.copy()
        preview.thumbnail((side, side))
        output = io.BytesIO()
        preview.save(output, format='JPEG', quality=80, optimize=True)
        parts = [label, {'type': 'image_url', 'image_url': {
            'url': 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode('ascii'),
        }}]
        if len(json.dumps(parts, ensure_ascii=False)) <= max_chars:
            return parts
    return []
