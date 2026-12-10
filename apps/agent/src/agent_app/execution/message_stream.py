"""Agent-owned presentation assembly; independent of providers and HTTP/SSE.

Tools preregister candidates; the LLM selects IDs in Markdown. Only actually
cited sources are published. Identity and reference metadata remain program-owned.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from agent_contracts.messages import (
    AIMessage, ContentBlock, ImageBlock, KnowledgeEntityBlock, MarkdownBlock,
    MESSAGE_EVENT_MODELS, MessageStatus, Reference,
)
from agent_contracts.citations import CitationScanner, citation_ids
from agent_contracts.block_candidates import BlockCandidate

from agent_app.execution.references import ReferenceRegistry
from agent_app.execution.model_output import ModelOutput
from agent_app.execution.block_candidates import BlockAdapter, BlockCandidateRegistry

OUTPUT_INSTRUCTIONS = '''消息输出格式（适用于直接回复，不改变工作区文件的格式）：
仅生成 Markdown 正文，不要生成 references JSON、<references_json>、消息 JSON 或参考文献列表。
工具返回资料中的 citation_id，以及 references 清单中的 id，均由程序预注册并与对应资料绑定。
引用某条资料时，在对应论断之后使用 [[cite:该资料已有的citation_id]]；必须原样复制，
不要自己分配 r1/r2，不要改写、猜测或拼接来源 ID。重复引用同一资料使用同一 ID。
可以引用当前结果或历史工具资料中仍明确给出的已注册 ID；没有合法 ID 的内容不要伪造引用。
只标记实际支撑该论断的来源，不要把全部检索结果都当参考文献。
不要在正文直接展示 paper_id、entity_id、citation_id 或用 arXiv 编号代替引用标记；
提到代表论文时可以正常写标题、作者和年份，再附对应引用标记。
程序自动组装来源字段、按正文首次引用编号；知识库论文优先跳转站内详情页。
消息/Block/Reference ID、时间、状态和版本均由程序生成，无需你重复提交来源元数据。
工具仍按问题需要选择和调用，不为凑引用额外检索；资料不足时如实说明。'''

OUTPUT_INSTRUCTIONS += '''
工具结果可能另含 block_candidates 清单（id、kind、title），这是可选的实体卡片或配图候选，不是引用来源。
根据用户需求选择是否展示卡片，可以不选、选一个或多个，不要默认展示全部候选。
需要展示时，在正文希望插入卡片的位置独立一行写 [[block:清单中已有的id]]，标记前后正常书写 Markdown。
只复制已注册候选 ID，不要使用 scholar_id/paper_id/entity_id 替代，不编造候选或卡片 JSON。
同一候选只需选择一次；引用仍使用 [[cite:已有citation_id]]，两种 ID 不可混用。
配图候选会在后续视觉资料中以“候选 ID + 元信息 + 图片”一一对应；结合图片内容和用户需求筛选，
仅选择本次实际附图的候选，不根据标题猜图，不选择标记为未附图的候选，不重复输出图片 Markdown。
卡片标记只用于直接回复，不写进工作区文件；代码、公式中的标记示例按原文展示。

卡片选择与正文组织：
1. 根据问题选择用途：推荐具体论文、学者、项目时，优先用卡片展示主要推荐对象；询问资助类型、政策、领域概况时，正文先回答，卡片用于说明有代表性的实例。
2. 数量由内容决定：不固定张数，也不默认全部展示。用户指定数量时尽量满足；只选部分对象时，简短说明选择重点。
3. 卡片跟着对应分析走：推荐按“选择理由 → 对应卡片 → 下一项分析”组织，但不强制每张卡片前都写一段理由。避免没有说明地在回答末尾堆放卡片。'''


class MessageStream:
    def __init__(self, emit: Callable[[str, dict], None], *, model: str,
                 snapshot: AIMessage | None = None, candidates: Iterable[Reference] = (),
                 block_adapters: Iterable[BlockAdapter] = (), block_candidates: Iterable[BlockCandidate] = ()) -> None:
        self.emit = emit
        self.message = snapshot or AIMessage(
            id=f'msg_{uuid.uuid4().hex}', created_at=time.time(), metadata={'model': model},
        )
        self.blocks = list(self.message.blocks)
        self.sources = ReferenceRegistry(self.message.references)
        for source in candidates:
            self.sources.upsert(source)
        self.block_candidates = BlockCandidateRegistry(block_adapters, block_candidates)
        self._block: MarkdownBlock | None = None
        self._parts: list[str] = []
        self._scanner = CitationScanner(markers=('cite', 'block'))
        self._response_parts: list[str] = []
        self._output = ModelOutput()
        self._used = dict.fromkeys(self._block_reference_ids())
        self._invalid_citations: set[str] = set()
        self._reference_errors: set[str] = set()
        self._invalid_blocks: set[str] = set()
        self.last_text = ''

    def _emit(self, name: str, **data: Any) -> None:
        # Validate before crossing the observer/persistence boundary.
        payload = MESSAGE_EVENT_MODELS[name].model_validate(data)
        self.emit(name, payload.model_dump(mode='json', exclude_none=True))

    def snapshot(self, status: MessageStatus = 'running', **metadata: Any) -> AIMessage:
        details = {**(self.message.metadata or {}), **metadata}
        if self._invalid_citations:
            details['invalid_citations'] = sorted(self._invalid_citations)
        if self._reference_errors:
            details['reference_errors'] = sorted(self._reference_errors)
        if self._invalid_blocks:
            details['invalid_block_candidates'] = sorted(self._invalid_blocks)
        ordered = dict.fromkeys(self._block_reference_ids())
        return AIMessage(**{
            **self.message.model_dump(), 'status': status, 'blocks': self.blocks,
            'references': [self.sources.references[key] for key in ordered if key in self.sources.references],
            'metadata': details,
        })

    def _block_reference_ids(self) -> list[str]:
        ids: list[str] = []
        for block in self.blocks:
            if isinstance(block, MarkdownBlock):
                ids.extend(citation_ids(block.content))
            elif isinstance(block, (ImageBlock, KnowledgeEntityBlock)) and block.reference_ids:
                ids.extend(block.reference_ids)
        return ids

    def emit_block(self, block: ContentBlock, *, references: Iterable[Reference] = ()) -> ContentBlock:
        if self._output.received or self._block is not None:
            self.end_block()
        return self._publish_block(block, references=references)

    def _publish_block(self, block: ContentBlock, *, references: Iterable[Reference] = ()) -> ContentBlock:
        self._close_markdown()
        existing_ids = {item.id for item in self.blocks}
        if block.id in existing_ids:
            block = block.model_copy(update={'id': f'block_{uuid.uuid4().hex}'})
        remapped: dict[str, str] = {}
        for source in references:
            reference, changed = self.sources.upsert(source)
            remapped[source.id] = reference.id
            if changed and reference.id in self._used:
                self._emit('reference_upsert', message_id=self.message.id, reference=reference)
        if isinstance(block, (ImageBlock, KnowledgeEntityBlock)) and block.reference_ids:
            resolved_ids: list[str] = []
            for raw_id in block.reference_ids:
                resolved = self.sources.resolve(remapped.get(raw_id, raw_id))
                if resolved is None:
                    continue
                if resolved.id not in self._used:
                    self._used[resolved.id] = None
                    self._emit('reference_upsert', message_id=self.message.id, reference=resolved)
                resolved_ids.append(resolved.id)
            block = block.model_copy(update={'reference_ids': resolved_ids or None})
        self._emit('block_start', message_id=self.message.id, block=block)
        self.blocks.append(block)
        self._emit('block_end', message_id=self.message.id, block_id=block.id)
        return block

    def start(self) -> None:
        self._emit('message_start', message=self.snapshot())

    def begin_response(self) -> None:
        self.end_block()
        self._response_parts = []
        self.last_text = ''

    def register_candidates(self, sources: Iterable[Reference]) -> tuple[Reference, ...]:
        registered = {}
        for source in sources:
            reference, changed = self.sources.upsert(source)
            registered[reference.id] = reference
            if changed and reference.id in self._used:
                self._emit('reference_upsert', message_id=self.message.id, reference=reference)
        return tuple(registered.values())

    def _safe_citation(self, key: str) -> str:
        reference = self.sources.resolve(key)
        if reference is None:
            self._invalid_citations.add(key)
            return '[引用不可用]'
        if reference.id not in self._used:
            self._used[reference.id] = None
            self._emit('reference_upsert', message_id=self.message.id, reference=reference)
        return f'[[cite:{reference.id}]]'

    def _append_markdown(self, text: str, *, final: bool = False) -> str:
        pieces = []
        visible = []

        def flush() -> None:
            ready = ''.join(pieces)
            pieces.clear()
            if ready:
                visible.append(self._write_markdown(ready))

        for part in self._scanner.feed(text, final=final):
            if part.marker_type == 'block' and (part.incomplete or part.reference_id is not None):
                if part.incomplete:
                    self._invalid_blocks.add(part.text)
                    pieces.append('[卡片选择不完整]')
                    continue
                identifier = part.reference_id
                if any(block.id == self.block_candidates.block_id(identifier) for block in self.blocks):
                    continue
                try:
                    block = self.block_candidates.build(identifier)
                except (ValueError, TypeError):
                    block = None
                if block is None:
                    self._invalid_blocks.add(identifier)
                    pieces.append('[卡片不可用]')
                else:
                    flush()
                    self._publish_block(block)
            elif part.incomplete:
                self._invalid_citations.add(part.text)
                pieces.append('[引用不完整]')
            elif part.reference_id is not None:
                pieces.append(self._safe_citation(part.reference_id))
            else:
                pieces.append(part.text)
        flush()
        return ''.join(visible)

    def _write_markdown(self, ready: str) -> str:
        if self._block is None:
            self._block = MarkdownBlock(id=f'block_{uuid.uuid4().hex}')
            self._emit('block_start', message_id=self.message.id, block=self._block)
        self._parts.append(ready)
        self._response_parts.append(ready)
        self._emit('block_delta', message_id=self.message.id, block_id=self._block.id, delta=ready)
        return ready

    def _close_markdown(self) -> None:
        if self._block is not None:
            self.blocks.append(MarkdownBlock(id=self._block.id, content=''.join(self._parts)))
            self._emit('block_end', message_id=self.message.id, block_id=self._block.id)
        self._block = None
        self._parts = []

    def append(self, text: str) -> str:
        return self._append_markdown(self._output.append(text))

    def end_block(self) -> str:
        if not self._output.received:
            return ''
        # Old sidecars may be echoed from historical context. Hide them, but never
        # trust their model-authored metadata as a source-registration fallback.
        tail, _records, errors = self._output.finish()
        self._reference_errors.update(errors)
        if self._output.has_references:
            self._reference_errors.add('unexpected_reference_sidecar')
        flushed = self._append_markdown(tail, final=True)
        self.last_text = ''.join(self._response_parts)
        self._response_parts = []
        self._close_markdown()
        self._scanner = CitationScanner(markers=('cite', 'block'))
        self._output = ModelOutput()
        return flushed

    def finish(self, status: MessageStatus, *, duration_ms: int) -> AIMessage:
        self.end_block()
        message = self.snapshot(status, duration_ms=duration_ms)
        self._emit('message_end', message=message)
        return message
