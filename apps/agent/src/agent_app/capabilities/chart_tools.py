"""配图工具：`draw_chart`（从被引数字渲图）与 `image_search`（取权威原图）。

移植 SZDR 的 `src/tools/draw-chart.tool.ts` 与 `image-search.tool.ts`，按本基座的能力裁剪：

- **draw_chart**：只用调用方**逐字给出**的数字渲染柱/折线/饼图，至少 2 个可比数据点参与比较；
  含中文时由 `cjkFont` 指定可用字体（否则图上中文是方框）。产物写入工作区，
  返回 markdown 图片行（指向图床端点），供报告直接引用。
- **image_search**：走 Exa（`EXA_API_KEY`）找图，取回后**缓存进工作区**再以图床 URL 返回——
  直接引用外链会因防盗链/失效而碎图。单张取不到不影响其余结果。

两个工具都需要工作区根（产物落盘 + 图床路径）；工作区未挂载时不注册（不宣称做不到的能力）。
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from agent_contracts.messages import ImageBlock, Reference

from agent_app.errors import BusinessError
from agent_app.integrations.public_web.security import BlockedUrlError
from agent_app.integrations.web_search.exa_images import ExaImageSearchError, fetch_image, search_images
from agent_app.execution.tools import Tool, ToolOutput, tool

IMAGE_DIR = 'images'                    # 工作区内的图目录
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGES = 10
# 中文标题/标签在图上的字体候选（matplotlib 找不到就退回默认，此时中文会显示为方框）
_CJK_FONTS = ('Microsoft YaHei', 'SimHei', 'PingFang SC', 'Noto Sans CJK SC',
              'Source Han Sans SC', 'WenQuanYi Zen Hei')


def _has_cjk(text: str) -> bool:
    return bool(re.search(r'[\u4e00-\u9fff]', text))


def _asset_url(session_id: str | None, relative: str) -> str:
    """图床地址：会话工作区文件端点（image_search/draw_chart 的产物都在工作区里）。"""
    path = f'{IMAGE_DIR}/{relative}'
    if session_id:
        return f'/api/v2/agent/assets/{session_id}/{path}'
    return f'/api/v2/agent/session/_/file?path={path}'


class ChartArgs(BaseModel):
    kind: str = Field(description='bar（柱）/ line（折线）/ pie（饼）')
    title: str = Field(default='', description='图题')
    values: list[float | str] = Field(description='数值；必须逐字来自被引来源，不得推算或估计')
    x_labels: list[str] = Field(default_factory=list, description='与 values 一一对应的标签')
    series_name: str = Field(default='', description='系列名（单系列时的图例文字）')


def render_chart(args: ChartArgs) -> bytes:
    """渲染图表为 PNG 字节；数据不合法（点数不足/长度不匹配）直接报错，不画半成品。"""
    try:
        import matplotlib
        matplotlib.use('Agg')                     # 服务端无显示环境
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出明确指引
        raise BusinessError(20004, f'绘图依赖未安装（matplotlib）：{exc}') from exc

    kind = args.kind.strip().lower()
    if kind not in ('bar', 'line', 'pie'):
        raise BusinessError(20001, f'draw_chart 只支持 bar / line / pie，收到 {args.kind!r}')
    labels = list(args.x_labels)
    # 允许 values 里混入纯数字字符串（模型常把表格里的数字原样搬过来）
    values: list[float] = []
    for item in args.values:
        try:
            values.append(float(str(item).replace(',', '').replace('%', '')))
        except ValueError as exc:
            raise BusinessError(20001, f'values 里有非数字项: {item!r}') from exc
    if len(values) < 2:
        raise BusinessError(20001, '至少需要 2 个可比数据点才成图（1 个点没有比较意义）')
    if labels and len(labels) != len(values):
        raise BusinessError(20001, f'x_labels（{len(labels)}）与 values（{len(values)}）数量必须一致')
    if not labels:
        labels = [str(index + 1) for index in range(len(values))]

    if _has_cjk(args.title) or any(_has_cjk(item) for item in labels):
        available = {font.name for font in font_manager.fontManager.ttflist}
        picked = next((name for name in _CJK_FONTS if name in available), None)
        if picked:
            plt.rcParams['font.sans-serif'] = [picked, *plt.rcParams['font.sans-serif']]
        plt.rcParams['axes.unicode_minus'] = False

    figure, axes = plt.subplots(figsize=(8, 4.8), dpi=140)
    try:
        if kind == 'pie':
            axes.pie(values, labels=labels, autopct='%1.1f%%', startangle=90)
            axes.axis('equal')
        elif kind == 'line':
            axes.plot(labels, values, marker='o', linewidth=2)
            axes.grid(True, alpha=0.3)
        else:
            axes.bar(labels, values)
            axes.grid(True, axis='y', alpha=0.3)
        if args.title:
            axes.set_title(args.title)
        if kind != 'pie' and args.series_name:
            axes.set_ylabel(args.series_name)
        if kind == 'bar' and max(len(str(item)) for item in labels) > 12:
            figure.autofmt_xdate(rotation=30)
        figure.tight_layout()
        import io
        buffer = io.BytesIO()
        figure.savefig(buffer, format='png', bbox_inches='tight')
        return buffer.getvalue()
    finally:
        plt.close(figure)


def chart_tool(*, workspace_root: Path | None, session_id: str | None = None,
               transport: httpx.BaseTransport | None = None) -> Tool:
    """工厂：产物落进工作区；未挂工作区时由组合根不注册本工具。"""

    @tool(name='draw_chart',
          description='用**调用方给定的**数字渲染柱/折线/饼图并自动展示图片块给用户。'
                      '数字必须逐字来自被引来源，不得推算、估计或补全；至少 2 个可比数据点。'
                      '标题与坐标轴标签优先用简洁英文（容器默认无中文字体，中文会显示方框）。',
          params=ChartArgs, timeout_s=180.0)
    async def draw_chart(args: ChartArgs) -> str | ToolOutput:
        import json as _json

        png = await asyncio.to_thread(render_chart, args)     # 绘图是 CPU 活，别阻塞事件循环
        if workspace_root is None:
            raise BusinessError(20004, '未挂载工作区，无法保存图表产物')
        target_dir = Path(workspace_root) / IMAGE_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        name = f'chart-{uuid.uuid4().hex[:12]}.png'
        (target_dir / name).write_bytes(png)
        url = _asset_url(session_id, name)
        caption = args.title or args.series_name or '图表'
        block = ImageBlock(
            id=f'block_{uuid.uuid4().hex}',
            url=url,
            alt=caption,
            caption=caption,
        )
        return ToolOutput(
            content=json.dumps({
                'path': f'{IMAGE_DIR}/{name}',
                'url': url,
                'markdown': f'![{caption}]({url})',
                'caption': caption,
                'data_points': len(args.values),
                'note': '图上的数字逐字来自给定 values；图表已通过图片块直接展示给用户，对话正文中请勿重复写 ![...](...)，仅在写入工作区 .md 文件时使用 markdown 字段。',
            }, ensure_ascii=False),
            blocks=(block,),
        )

    return draw_chart


class ImageSearchArgs(BaseModel):
    query: str
    limit: int = Field(default=5, description='返回张数（1-10）')


def image_search_tool(*, workspace_root: Path | None, session_id: str | None = None,
                      transport: httpx.BaseTransport | None = None) -> Tool:
    """工厂：Exa 找图 → 取回缓存进工作区 → 返回图床 URL（外链会碎图，所以必须落盘）。"""

    @tool(name='image_search',
          description='按关键词找权威配图（Exa 检索），取回后缓存并返回图片 markdown。'
                      '优先政府/国际组织/学术机构/官方数据库的原始图。',
          params=ImageSearchArgs, timeout_s=180.0)
    async def image_search(args: ImageSearchArgs) -> str | ToolOutput:
        if workspace_root is None:
            raise BusinessError(20004, '未挂载工作区，无法缓存图片')
        limit = max(1, min(args.limit, MAX_IMAGES))
        try:
            images = await search_images(args.query, limit, transport=transport)
        except ExaImageSearchError as exc:
            raise BusinessError(20004, str(exc)) from exc
        target_dir = Path(workspace_root) / IMAGE_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        cached: list[dict[str, str]] = []
        for item in images:
            if len(cached) >= limit:
                break
            saved = await asyncio.to_thread(
                _cache_image, target_dir, item, session_id, transport)
            if saved:
                cached.append(saved)
        if not cached:
            # Keep missing search links distinct from download/cache failures.
            return ToolOutput(
                content=json.dumps({
                    'provider': 'Exa',
                    'query': args.query,
                    'images': [],
                    'markdown': '',
                    'unavailable': 'image_search',
                    'reason': 'image_download_or_cache_failed' if images else 'no_image_links',
                    'candidate_count': len(images),
                    'note': ('Exa 返回了图片链接，但尝试的图片均未能下载并缓存。'
                             if images else '本次 Exa 搜索结果没有可用图片链接。')
                            + '可根据已有证据使用 draw_chart 绘图，或不配图。',
                }, ensure_ascii=False))
        image_blocks: list[ImageBlock] = []
        refs: list[Reference] = []
        for item in cached:
            source_url = (item.get('source_url') or '').strip()
            ref_ids: list[str] | None = None
            parsed_source = urlparse(source_url)
            if parsed_source.scheme in {'http', 'https'} and parsed_source.netloc:
                ref_id = f'ref_{uuid.uuid4().hex}'
                refs.append(Reference(
                    id=ref_id,
                    type='webpage',
                    title=(item.get('caption') or parsed_source.netloc).strip() or '网络图片',
                    url=source_url,
                ))
                ref_ids = [ref_id]
            caption = item.get('caption') or None
            image_blocks.append(ImageBlock(
                id=f'block_{uuid.uuid4().hex}',
                url=item['image_url'],
                alt=caption,
                caption=caption,
                reference_ids=ref_ids,
            ))
        return ToolOutput(
            content=json.dumps({
                'provider': 'Exa',
                'query': args.query,
                'images': cached,
                'markdown': '\n\n'.join(item['markdown'] for item in cached),
                'note': '图片已通过图片块直接展示给用户，对话正文中请勿重复写 ![...](...)；报告里请在文字中标明来源页。',
            }, ensure_ascii=False),
            blocks=tuple(image_blocks),
            references=tuple(refs),
        )

    return image_search


def _cache_image(target_dir: Path, item: dict[str, str], session_id: str | None,
                 transport: httpx.BaseTransport | None) -> dict[str, str] | None:
    """Fetch via the Exa/public-web integration, then persist the product artifact."""
    try:
        fetched = fetch_image(item['imageUrl'], max_bytes=MAX_IMAGE_BYTES, transport=transport)
        if fetched is None:
            return None
        data, extension = fetched
        ext = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif'}.get(
            extension, extension.split('/')[-1]
        )
        name = f'image-{uuid.uuid4().hex[:12]}.{ext}'
        (target_dir / name).write_bytes(data)
        url = _asset_url(session_id, name)
        caption = item.get('title') or urlparse(item['imageUrl']).netloc
        return {'title': caption, 'image_url': url, 'source_url': item.get('sourceUrl', ''),
                'markdown': f'![{caption}]({url})'}
    except (BlockedUrlError, ValueError, OSError):
        return None
