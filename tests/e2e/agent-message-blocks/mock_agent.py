"""Deterministic Agent V2 HTTP fixture. Deliberately does not validate AIMessage.

The real Backend must accept/reject the payload; no Runtime or LLM is imported.
"""
from __future__ import annotations

from collections import Counter
import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse

OWNER = 'anon:00000000-0000-4000-8000-000000000088'
TOKEN = 'e2e-message-blocks-service-only'
SCENARIOS = {
    'markdown_context': {'title': 'Markdown 插卡上下文',
                         'prompt': '用嵌套列表和引用介绍学者与论文，穿插卡片，并保留真实代码示例。'},
    'funding': {'title': 'Funding Card 完整信息与分类去重',
                'prompt': '请介绍这个科研资助项目，并给出基金详情入口。'},
    'funding_zero': {'title': 'Funding Card 零篇论文与缺省分类',
                     'prompt': '关联论文数为零的基金如何展示？'},
    'funding_missing_count': {'title': 'Funding Card 缺失论文数',
                              'prompt': '请展示基金信息，未知的论文数不要补零。'},
    'funding_null_count': {'title': 'Funding Card null 论文数',
                           'prompt': '只有分类、没有类型和有效论文数时如何展示？'},
    'funding_no_data': {'title': 'Funding Card 仅标题兼容',
                        'prompt': '请给我基金详情入口。'},
    'funding_invalid_data': {'title': 'Funding Card 未定义字段',
                             'prompt': '请介绍这个基金项目。',
                             'fallback': '**基金卡片暂不可用：附加信息包含未定义字段。**'},
    'funding_invalid_count': {'title': 'Funding Card 非法论文数',
                              'prompt': '请展示基金关联论文数。',
                              'fallback': '**基金卡片暂不可用：关联论文数必须是非负整数或 null。**'},
    'funding_invalid_field': {'title': 'Funding Card 未定义的来源字段',
                              'prompt': '请提供基金详情入口。',
                              'fallback': '**基金卡片暂不可用：实体包含未定义的来源字段。**'},
    'author': {'title': 'Author Card 完整信息',
               'prompt': '请介绍一位研究机器学习和计算机视觉的学者，给出机构、研究主题和学术统计。'},
    'author_sparse': {'title': 'Author Card 英文与零值',
                      'prompt': '只知道学者的英文姓名和英文简介时，卡片如何展示？'},
    'author_broken_avatar': {'title': 'Author Card 头像加载失败',
                             'prompt': '介绍学者的研究方向，并提供学者详情入口。'},
    'author_no_data': {'title': 'Author Card 仅标题兼容',
                       'prompt': '请给我一个学者详情入口。'},
    'author_invalid_data': {'title': 'Author Card 未定义字段', 'prompt': '请介绍这位学者。',
                           'fallback': '**学者卡片暂不可用：附加信息包含未定义字段。**'},
    'author_invalid_metrics': {'title': 'Author Card 非法统计值', 'prompt': '请介绍这位学者的引用情况。',
                              'fallback': '**学者卡片暂不可用：统计值必须是非负整数或 null。**'},
    'author_unsafe_avatar': {'title': 'Author Card 头像地址不安全', 'prompt': '请展示学者资料及头像。',
                            'fallback': '**学者卡片暂不可用：头像必须使用可访问的资源地址。**'},
    'references': {'title': 'References 悬停与来源面板',
                   'prompt': '请结合论文和网页资料，说明如何理解并优化机器人策略的推理开销，并给出便于进一步阅读的来源。'},
    'file': {'title': 'File Block 正常下载',
             'prompt': '我明天要讲 Transformer 的整体架构。请把各模块的输入和作用整理成一份可以用 Excel 打开的对照表，再给我一份阅读笔记，方便会前复习。'},
    'file_unknown': {'title': 'File Block 通用文件类型',
                     'prompt': '把 Transformer 架构的学习资料给我一个文件入口，我下载后再整理。'},
    'file_missing': {'title': 'File Block 文件不存在',
                     'prompt': '我想下载 Transformer 的架构对照表，再核对一下解码器的组成。'},
    'file_unsafe_url': {'title': 'File Block 地址不安全',
                       'prompt': '请把 Transformer 的阅读笔记作为文件发给我。',
                       'fallback': '**文件暂不可用：下载地址未通过校验。**\n\n文件必须通过会话授权入口访问，不能直接使用服务器本地路径。'
                                   '你可以先按编码器、掩码自注意力、交叉注意力三个部分整理阅读笔记。'},
    'file_invalid_mime': {'title': 'File Block 文件类型不合法',
                         'prompt': '请把 Transformer 的模块对照表导出为 CSV 文件。',
                         'fallback': '**文件卡片暂不可用：文件类型格式不合法。**\n\n'
                                     '对照表应包含模块、主要输入、作用和阅读注意点四列；文件类型信息补齐后再提供下载入口。'},
    'image': {'title': 'Image Block 正常',
              'prompt': '请结合 Transformer 原论文的架构图，解释编码器和解码器分别做什么，以及它们如何交互。'},
    'no_caption': {'title': 'Image Block 无说明文字',
                   'prompt': '给我一张 Transformer 编码器—解码器架构图即可，不需要图注，方便我对照论文阅读。'},
    'broken': {'title': 'Image Block 图片加载失败',
               'prompt': '我在看 Transformer 的解码器，能结合架构图解释掩码自注意力和交叉注意力的区别吗？'},
    'unsafe_url': {'title': 'Image Block 地址不安全',
                   'prompt': '请展示 Transformer 的整体结构，并概括输入到输出的处理流程。',
                   'fallback': '**图片暂不可用：资源地址未通过安全校验。**\n\n'
                               '你可以先按这条路径理解：输入嵌入与位置编码 → 编码器 → 解码器 → 线性层与 Softmax。'
                               '编码器提供输入序列的上下文表示，解码器结合已生成的内容逐步预测下一个词。'},
    'missing_reference': {'title': 'Image Block 来源缺失',
                          'prompt': '请给出 Transformer 原论文的架构图，并标注图片来源。',
                          'fallback': '**图片暂未展示：来源记录不完整，无法提供可核验的引用。**\n\n'
                                      'Transformer 的编码器使用自注意力理解输入，解码器通过交叉注意力读取编码器输出。'
                                      '架构原图可在《Attention Is All You Need》的 Figure 1 中查阅。'},
    'duplicate_block': {'title': 'Image Block 重复标识',
                        'prompt': '请用一张整体架构图说明 Transformer 的编码器—解码器结构，避免重复展示。',
                        'fallback': '**图片暂未展示：返回的图片存在重复标识。**\n\n'
                                    '编码器和解码器分别由多层模块堆叠而成。每层都包含注意力与前馈网络，'
                                    '并通过残差连接和层归一化组织信息流；解码器还增加了读取编码器输出的交叉注意力。'},
    'paper': {'title': 'Paper Card 正常',
              'prompt': 'Diffusion Policy 的推理需要多步去噪。有没有减少采样步数的相关论文？推荐一篇，并告诉我阅读时应该重点关注什么。'},
    'paper_empty': {'title': 'Paper Card 仅标题',
                    'prompt': '给我一个少步生成机器人动作的论文入口就好，我想自己打开详情阅读。'},
    'paper_invalid_data': {'title': 'Paper Card 附加字段不合法',
                          'prompt': '推荐一篇使用流匹配加速机器人策略推理的论文，附上作者、发表信息和摘要。',
                          'fallback': '**论文卡片暂不可用：附加信息包含不支持的字段。**\n\n'
                                      '建议阅读《Fast Flow-based Visuomotor Policies via Conditional Optimal Transport Couplings》。'
                                      '它关注如何结合条件信息构造最优传输耦合，让机器人动作的流生成能够使用更少的积分步数。'},
    'paper_missing_reference': {'title': 'Paper Card 来源缺失',
                               'prompt': '请推荐一篇少步机器人策略论文，并给出与正文对应的参考来源。',
                               'fallback': '**论文卡片暂未展示：引用缺少对应的来源记录。**\n\n'
                                           '相关方向是利用条件最优传输耦合改善流匹配策略的少步生成。'
                                           '阅读时可以重点比较耦合方式、采样步数和闭环控制效果；完整引用关联补齐前，不显示来源角标。'},
    'paper_invalid_year': {'title': 'Paper Card 年份不合法',
                          'prompt': '请推荐一篇关于机器人流策略的论文，并注明它的发表年份和会议。',
                          'fallback': '**论文卡片暂不可用：发表年份未通过校验。**\n\n'
                                      '可关注《Fast Flow-based Visuomotor Policies via Conditional Optimal Transport Couplings》。'
                                      '这项工作研究流策略的少步推理；当前返回的卡片年份异常，因此不展示这份结构化卡片。'},
}
CASES = tuple(SCENARIOS)
ASSET = Path(__file__).parent / 'assets' / 'transformer-architecture.png'
ENTITY_ASSETS = ASSET.parent / 'KnowledgeEntity'
PAPER_CARD = json.loads((ENTITY_ASSETS / 'paper-card.json').read_text(encoding='utf-8'))
PAPER_DETAIL = json.loads((ENTITY_ASSETS / 'paper-detail.json').read_text(encoding='utf-8'))
AUTHOR_CARD = json.loads((ENTITY_ASSETS / 'author-card.json').read_text(encoding='utf-8'))
FUNDING_CARD = json.loads((ENTITY_ASSETS / 'funding-card.json').read_text(encoding='utf-8'))
FILE_DIR = ASSET.parent / 'FileBlock'
FILE_BLOCKS = json.loads((FILE_DIR / 'blocks.json').read_text(encoding='utf-8'))
FILE_ASSETS = {
    'exports/' + FILE_BLOCKS[0]['filename']: (FILE_DIR / 'transformer-architecture.csv', 'text/csv'),
    'exports/' + FILE_BLOCKS[1]['filename']: (FILE_DIR / 'transformer-reading-notes.md', 'text/markdown'),
    'exports/Transformer架构资料.dat': (FILE_DIR / 'transformer-reading-notes.md', 'application/octet-stream'),
}
NOW = '2026-12-03T00:00:00+00:00'


def references_fixture(origin):
    internal = {'id': 'internal_ref', 'type': 'paper', 'title': PAPER_CARD['title'], 'entity_id': PAPER_CARD['entity_id'],
                **{key: PAPER_CARD['data'][key] for key in ('authors', 'venue', 'year', 'abstract')}}
    external = {'id': 'external_ref', 'type': 'paper', 'title': 'Attention Is All You Need',
                'authors': ['Ashish Vaswani', 'Noam Shazeer', 'Niki Parmar'], 'venue': 'NeurIPS', 'year': 2017,
                'url': origin + '/__e2e__/paper-source', 'doi': '10.48550/arXiv.1706.03762',
                'abstract': 'The Transformer uses attention mechanisms to connect an encoder and a decoder, replacing recurrent and convolutional layers. Multi-head attention and positional information support contextual representations and autoregressive sequence generation.'}
    page = {'id': 'web_ref', 'type': 'webpage', 'title': '机器人策略推理开销阅读指南', 'url': origin + '/__e2e__/web-source',
            'abstract': '阅读生成式策略时，需要区分网络单次前向耗时、采样步数与闭环控制频率。把论文的方法与部署瓶颈分开对照，有助于找到真正值得优化的环节。'}
    return dict(id='message_references', role='assistant', status='done', created_at=1796256000.0, schema_version=1,
                metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'}, references=[page, external, internal],
                blocks=[{'id': 'body', 'type': 'markdown', 'content':
                         '对于少步生成机器人动作，建议先阅读条件最优传输耦合的流策略工作，关注条件信息如何影响生成轨迹与积分步数。[[cite:internal_ref]]\n\n'
                         '注意力模块则可以从 Transformer 原论文开始理解，重点区分自注意力与交叉注意力。[[cite:external_ref]]\n\n'
                         '做部署对比时，还应把单步计算、采样步数与控制频率分开记录，避免把不同来源的延迟指标混在一起。[[cite:web_ref]] '
                         '回到流策略本身，减少采样步数也需要检查动作质量和任务成功率。[[cite:internal_ref]]'}])


def file_fixture(case, session_id=None):
    session_id = session_id or 'ses_file_preview'
    files = deepcopy(FILE_BLOCKS)
    for block in files:
        block['url'] = block['url'].format(session_id=session_id)
    if case in {'file_unknown', 'file_missing'}:
        files = files[:1]
        filename = 'Transformer架构资料.dat' if case == 'file_unknown' else 'Transformer历史对照表.csv'
        files[0].update(filename=filename, mime_type='application/octet-stream' if case == 'file_unknown' else 'text/csv',
                        url=f'/api/v2/agent/session/{session_id}/file?' + urlencode({'path': 'exports/' + filename, 'download': 'true'}))
    elif case == 'file_unsafe_url':
        files[0]['url'] = 'file:///srv/workspace/notes.csv'
    elif case == 'file_invalid_mime':
        files[0]['mime_type'] = 'csv'
    intro = ('我把复习材料整理成了两份文件：**模块对照表**便于快速查阅，**阅读笔记**保留更完整的解释。\n\n'
             '对照表包含模块、主要输入、作用和阅读注意点。建议先看编码器自注意力、解码器掩码自注意力与交叉注意力三行，'
             '重点记住它们的信息来源不同：前两者处理各自序列，交叉注意力把编码器输出连接到目标生成。')
    if case == 'file_unknown':
        intro = '这里是 Transformer 架构学习资料的文件入口。下载后可以对照原论文 Figure 1，复习注意力的信息来源、目标序列右移和残差连接。'
    elif case == 'file_missing':
        intro = '你要找的是之前整理的 Transformer 模块对照表。下面保留了文件入口；若文件已经失效，可以重新导出，不影响先按编码器、解码器和交叉注意力三个部分复习。'
    references = []
    if case == 'file':
        intro += '[[cite:paper_ref]]'
        references = [{'id': 'paper_ref', 'type': 'paper', 'title': 'Attention Is All You Need',
                       'url': 'https://arxiv.org/abs/1706.03762',
                       'authors': ['Ashish Vaswani', 'Noam Shazeer'], 'year': 2017,
                       'venue': 'NeurIPS', 'doi': '10.48550/arXiv.1706.03762',
                       'abstract': 'Transformer 以注意力机制组织编码器和解码器，用自注意力建模序列内部关联，并通过交叉注意力连接输入表示与目标生成。'}]
    return dict(id='message_' + case, role='assistant', status='done', created_at=1796256000.0, schema_version=1,
                metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'}, references=references,
                blocks=[{'id': 'intro', 'type': 'markdown', 'content': intro}, *files,
                        {'id': 'outro', 'type': 'markdown', 'content':
                         '复习时可以先用对照表串起整体流程，再阅读笔记里的三个自查问题。'
                         'CSV 可用 Excel 等表格工具打开；Markdown 笔记可直接用文本编辑器阅读。\n\n'
                         '两份材料依据《Attention Is All You Need》的架构描述整理，复习时建议对照原论文 Figure 1 阅读。[[cite:paper_ref]]' if case == 'file' else
                         '建议保留原论文作为核对依据：Attention Is All You Need，NeurIPS 2017，https://arxiv.org/abs/1706.03762 。'}])


def paper_fixture(case):
    card = deepcopy(PAPER_CARD)
    references = [dict(id='paper_ref', type='paper', title=card['title'], entity_id=card['entity_id'],
                       url=PAPER_DETAIL.get('pdf_url') or PAPER_DETAIL.get('pdfUrl'),
                       authors=card['data']['authors'], year=card['data']['year'], venue=card['data']['venue'], abstract=card['data']['abstract']),
                  dict(id='intro_ref', type='paper', title='Diffusion Policy: Visuomotor Policy Learning via Action Diffusion',
                       url='https://arxiv.org/abs/2303.04137', authors=['Cheng Chi', 'Zhenjia Xu', 'Siyuan Feng'],
                       year=2023, venue='RSS')]
    blocks = [{'id': 'intro', 'type': 'markdown', 'content':
               '可以先把 Diffusion Policy 作为对照：它根据视觉观测，通过多步去噪生成动作序列。'
               '这类方法能够表达复杂的动作分布，但采样开销会影响实时控制。[[cite:intro_ref]]\n\n'
               '如果你关注的是**减少推理步数**，建议进一步阅读下面这篇 CoRL 2025 论文。'}, card,
              {'id': 'outro', 'type': 'markdown', 'content':
               '**阅读时建议重点关注三点：**\n\n'
               '1. 条件信息如何进入最优传输耦合，为什么直接匹配噪声与动作样本还不够。\n'
               '2. 耦合方式如何影响生成轨迹，以及少步积分下的动作质量。\n'
               '3. 与 Diffusion Policy 对比时，采样步数、成功率和真实机器人实验分别说明了什么。[[cite:paper_ref]]\n\n'
               '若你的系统主要瓶颈是推理延迟，这篇论文比单纯追求更复杂的策略网络更值得优先对照。'}]
    if case == 'paper_empty':
        card.pop('reference_ids')
        card['data'] = {}
        blocks = [{'id': 'intro', 'type': 'markdown', 'content':
                   '可以从这篇论文读起。它讨论如何借助条件最优传输耦合，减少机器人流策略生成动作所需的积分步数。'
                   '你可以打开论文详情，进一步查看作者、摘要和原文入口。'}, card]
        references = []
    elif case == 'paper_invalid_data':
        card['data']['unknown_field'] = 'must be rejected'
    elif case == 'paper_missing_reference':
        card['reference_ids'] = ['missing']
    elif case == 'paper_invalid_year':
        card['data']['year'] = 9999
    return dict(id='message_' + case, role='assistant', status='done', created_at=1796256000.0,
                schema_version=1, metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
                blocks=blocks, references=references)


def author_fixture(case, origin):
    # Fictional profile, explicitly identified as Mock. The ID is supplied by
    # the same mock knowledge endpoint below, never derived from a name.
    card = deepcopy(AUTHOR_CARD)
    card['data']['avatar_path'] = origin + card['data']['avatar_path']
    if case == 'author_sparse':
        card['title'] = card['data']['name_en']
        card['data'] = {'name_zh': None, 'name_en': card['title'], 'avatar_path': None,
                        'affiliations': None, 'topics': [], 'bio_zh': None,
                        'bio_en': 'Studies machine learning and computer vision.',
                        'metrics': {'source_work_count': 0, 'citation_count': None, 'i10_index': 0}}
    elif case == 'author_broken_avatar':
        card['data']['avatar_path'] = origin + '/__e2e__/assets/missing-avatar.png'
    elif case == 'author_no_data':
        card.pop('data')
    elif case == 'author_invalid_data':
        card['data']['metrics']['paper_count'] = 128
    elif case == 'author_invalid_metrics':
        card['data']['metrics']['citation_count'] = -1
    elif case == 'author_unsafe_avatar':
        card['data']['avatar_path'] = 'file:///srv/portraits/scholar.png'
    return dict(id='message_' + case, role='assistant', status='done', created_at=1796256000.0,
                schema_version=1, metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
                blocks=[{'id': 'intro', 'type': 'markdown', 'content': '以下为虚构学者资料的 Mock 演示。'}, card],
                references=[])


def funding_fixture(case):
    # Fictional Mock record; its stable ID/name are also returned by the mock
    # funding candidate endpoint. No Agent inference or live knowledge query.
    card = deepcopy(FUNDING_CARD)
    if case == 'funding_zero':
        card['data'] = {'paper_count': 0}
    elif case == 'funding_missing_count':
        card['data'].pop('paper_count')
    elif case == 'funding_null_count':
        card['data'] = {'funding_type': None, 'program_category': None,
                        'navigation_categories': ['环境条件项目系列'], 'paper_count': None}
    elif case == 'funding_no_data':
        card.pop('data')
    elif case == 'funding_invalid_data':
        card['data']['amount'] = 100
    elif case == 'funding_invalid_count':
        card['data']['paper_count'] = -1
    elif case == 'funding_invalid_field':
        card['reference_ids'] = []
    return dict(id='message_' + case, role='assistant', status='done', created_at=1796256000.0,
                schema_version=1, metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
                blocks=[{'id': 'intro', 'type': 'markdown', 'content': '以下为虚构科研资助资料的 Mock 演示。'}, card],
                references=[])


def message_fixture(case='image', origin=None, session_id=None):
    if case == 'markdown_context':
        return json.loads((ASSET.parent / 'markdown-card-context.json').read_text(encoding='utf-8'))
    if case.startswith('funding'):
        return funding_fixture(case)
    if case.startswith('author'):
        return author_fixture(case, origin or os.environ.get('E2E_AGENT_ORIGIN', 'http://127.0.0.1:18101'))
    if case == 'references':
        return references_fixture(origin or os.environ.get('E2E_AGENT_ORIGIN', 'http://127.0.0.1:18101'))
    if case.startswith('file'):
        return file_fixture(case, session_id)
    if case.startswith('paper'):
        return paper_fixture(case)
    origin = origin or os.environ.get('E2E_AGENT_ORIGIN', 'http://127.0.0.1:18101')
    image = {'id': 'image_transformer', 'type': 'image',
             'url': origin + '/__e2e__/assets/transformer-architecture.png',
             'alt': 'Transformer 编码器与解码器架构图',
             'caption': 'Transformer 原论文 Figure 1：编码器与解码器架构。',
             'reference_ids': ['paper_ref']}
    if case == 'no_caption':
        image.update(caption='', reference_ids=[])
    elif case == 'broken':
        image['url'] = origin + '/__e2e__/assets/missing.png'
    elif case == 'unsafe_url':
        image['url'] = 'javascript:alert(1)'
    elif case == 'missing_reference':
        image['reference_ids'] = ['absent_ref']
    intro = ('Transformer 可以分成两条主线：**编码器理解输入，解码器逐步生成输出**。'
             '下面的原论文架构图展示了二者的连接方式。')
    if case == 'no_caption':
        intro = '这是 Transformer 的编码器—解码器整体架构图，左侧为编码器，右侧为解码器。'
    elif case == 'broken':
        intro = ('解码器中的两种注意力处理不同的信息：**掩码自注意力只读取已经生成的位置，'
                 '交叉注意力读取编码器提供的输入表示**。可以对照原论文架构图右侧的两个注意力子层理解。')
    blocks = [{'id': 'intro', 'type': 'markdown', 'content': intro}, image]
    if case != 'no_caption':
        blocks.append({'id': 'outro', 'type': 'markdown', 'content':
                       '**沿着数据流阅读：**\n\n'
                       '- **输入侧**：词嵌入与位置编码相加，送入编码器。\n'
                       '- **编码器**：自注意力聚合输入上下文，前馈网络进一步变换表示。\n'
                       '- **解码器**：先用掩码自注意力处理已有输出，再通过交叉注意力读取编码结果。\n'
                       '- **输出侧**：线性层与 Softmax 给出下一个词的概率分布。\n\n'
                       '训练时，掩码用于阻止当前位置看到后面的目标词；生成时，解码器按顺序扩展输出。'})
    if case == 'image':
        blocks[0]['content'] = (
            '可以。读这张图时，先抓住一条主线：**编码器把输入序列变成带上下文的信息表示，'
            '解码器一边读取这些表示，一边根据已经生成的内容预测下一个词。**\n\n'
            '以机器翻译为例，编码器接收整句源语言，解码器逐步生成目标语言。'
            '图的左半边是编码器，右半边是解码器，中间横向连接的箭头就是二者交换信息的通道。'
            '下面按“从下往上、先左后右”的顺序来看。')
        blocks[-1]['content'] = (
            '### 1. 底部：词嵌入与位置编码\n\n'
            '输入的每个 token 先被映射为向量，再与位置编码相加。'
            '注意力机制可以直接建立不同位置之间的联系，但仅靠这种计算并不能区分词序，'
            '所以模型还需要知道每个 token 位于序列的哪个位置。'
            '图中左右两侧都有位置编码：左侧作用于输入序列，右侧作用于目标序列。\n\n'
            '### 2. 左侧编码器：理解整句输入\n\n'
            '编码器每一层主要包含两个子层：\n\n'
            '- **多头自注意力**：每个位置都可以从输入的其他位置聚合信息。'
            '这里的 Query、Key、Value 都来自同一输入表示，所以称为“自注意力”。\n'
            '- **逐位置前馈网络**：对注意力输出进行进一步变换。各位置使用同一组网络参数，'
            '但分别处理各自的向量。\n\n'
            '“多头”意味着模型可以在不同的表示子空间中学习不同的关联。'
            '经过多层处理，每个位置的表示既包含自身的信息，也融合了整句的上下文。'
            '图中的 `N×` 表示这组结构重复堆叠；原始 Transformer 使用了六层编码器和六层解码器。[[cite:paper_ref]]\n\n'
            '### 3. 右侧解码器：结合已有输出继续生成\n\n'
            '解码器比编码器多一个注意力子层，按图中自下而上的顺序分别是：\n\n'
            '1. **掩码自注意力**：处理目标序列中已经可见的内容，不能读取当前位置后面的目标词。'
            '这保证了模型训练时不会提前看到答案。\n'
            '2. **编码器—解码器交叉注意力**：读取源序列的信息。'
            'Query 来自解码器当前表示，Key 和 Value 来自编码器最终输出。\n'
            '3. **逐位置前馈网络**：进一步整合和变换前面获得的信息。\n\n'
            '因此，解码器在决定下一个词时，会同时考虑两件事：**前面已经说了什么，以及输入句子表达了什么。**'
            '前者主要由掩码自注意力处理，后者通过交叉注意力接入。\n\n'
            '### 4. 中间的箭头：两部分究竟怎样交互\n\n'
            '编码器输出并不是直接拼到解码器的输出词后面，而是作为交叉注意力可查询的信息。'
            '解码器在不同生成位置上，可以对源序列的不同部分分配不同权重。\n\n'
            '| 模块 | 主要读取的信息 | 解决的问题 |\n'
            '| --- | --- | --- |\n'
            '| 编码器自注意力 | 整个输入序列 | 输入内部有哪些上下文关系？ |\n'
            '| 解码器掩码自注意力 | 当前可见的目标序列 | 已有输出提供了什么约束？ |\n'
            '| 交叉注意力 | 编码器输出 | 当前生成需要关注输入的哪一部分？ |\n\n'
            '例如，把 “I love reading” 翻译成中文时，编码器先处理完整的英文输入。'
            '解码器生成“我”之后，会结合已有目标内容和编码器表示继续预测后面的词。'
            '这个过程不要求中英文词逐个一一对应，跨语言的信息关联由注意力权重来学习。\n\n'
            '### 5. Add & Norm、输出层，以及训练与生成的区别\n\n'
            '图中每个子层旁边的回路表示**残差连接**，`Add & Norm` 表示将子层输出与其输入相加后做层归一化。'
            '它们帮助信息在深层网络中传播，是整套结构的重要组成部分。'
            '顶部的 Linear 与 Softmax 则把解码器表示映射为词表上各个 token 的概率。\n\n'
            '右下角的 `Outputs (shifted right)` 尤其值得注意：训练时，目标序列右移后作为解码器输入，'
            '模型在每个位置预测下一个 token；结合因果掩码，多个目标位置可以并行计算。'
            '实际生成时没有完整目标句，模型需要逐步选择新 token，再继续生成。[[cite:paper_ref]]\n\n'
            '**把整张图串起来就是：输入序列经过编码器得到上下文表示，解码器通过交叉注意力读取它，'
            '再结合已经生成的目标内容，逐步形成输出序列。**'
            '这张图描述的是原论文的编码器—解码器 Transformer；理解后再看仅编码器或仅解码器模型，会更容易分清它们保留了哪些部分。')
    if case == 'duplicate_block':
        blocks.append(deepcopy(image))
    message = {'id': 'message_' + case, 'role': 'assistant', 'status': 'done',
            'created_at': 1796256000.0, 'schema_version': 1,
            'metadata': {'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
            'blocks': blocks,
            'references': [{'id': 'paper_ref', 'type': 'paper', 'title': 'Attention Is All You Need',
                            'url': 'https://arxiv.org/abs/1706.03762', 'entity_id': None,
                            'authors': ['Ashish Vaswani', 'Noam Shazeer'], 'year': 2017,
                            'venue': 'NeurIPS', 'doi': '10.48550/arXiv.1706.03762'}]}
    if case == 'image':
        message['references'][0]['abstract'] = (
            'The Transformer models sequences with attention-based encoder and decoder stacks. '
            'Multi-head self-attention builds contextual representations, while cross-attention '
            'allows the decoder to retrieve information from the encoded input. Positional encodings '
            'represent token order, and causal masking prevents access to future target tokens. '
            'This architecture supports parallel computation during training and generates output '
            'one token at a time during inference, without recurrent or convolutional sequence layers.')
    return message


def final_text_fixture(case, session_id=None):
    """Meaningful legacy text, including distinct diagnostics for rejected data.

    This is authored fixture content, not Backend-generated error diagnosis.
    Keep it in the original final_text channel to exercise the real fallback.
    """
    if fallback := SCENARIOS[case].get('fallback'):
        return fallback
    message = message_fixture(case, session_id=session_id)
    parts = [block['content'] if block['type'] == 'markdown' else block.get('title', block.get('filename', ''))
             for block in message['blocks'] if block['type'] in {'markdown', 'knowledge_entity', 'file'}]
    return re.sub(r'\[\[cite:[^\]]+\]\]', '', '\n\n'.join(parts))


def events_fixture(case, origin=None, session_id=None):
    message = message_fixture(case, origin, session_id)
    events = [('message_start', {'message': {**message, 'status': 'running', 'blocks': [], 'references': []}})]
    events += [('reference_upsert', {'message_id': message['id'], 'reference': reference})
               for reference in message['references']]
    for block in message['blocks']:
        start = {**block, 'content': ''} if block['type'] == 'markdown' else block
        events.append(('block_start', {'message_id': message['id'], 'block': start}))
        if block['type'] == 'markdown':
            events.append(('block_delta', {'message_id': message['id'], 'block_id': block['id'], 'delta': block['content']}))
        events.append(('block_end', {'message_id': message['id'], 'block_id': block['id']}))
    events.append(('message_end', {'message': message}))
    suffix = case + ('__' + session_id if session_id and case.startswith('file') else '')
    return [dict(task_id='task_' + suffix, run_id='run_' + suffix, seq=index + 1,
                 turn=1, name=name, data=data, occurred_at=NOW)
            for index, (name, data) in enumerate(events)]


def app_factory():
    calls = Counter()
    file_sessions = set()
    app = FastAPI(title='Agent message blocks mock (test only)')

    @app.middleware('http')
    async def count_calls(request, call_next):
        if request.url.path.startswith('/internal/v2/') or request.url.path == '/api/kg/paper':
            calls[request.url.path] += 1
        return await call_next(request)

    def authenticate(authorization: str = Header(default='')):
        if authorization != f'Bearer {TOKEN}':
            raise HTTPException(401)

    def case_for(identifier, prefix):
        case = identifier.removeprefix(prefix).split('__', 1)[0]
        if case not in CASES:
            raise HTTPException(404)
        return case

    def file_session(identifier):
        if '__' not in identifier:
            return None
        session_id = identifier.split('__', 1)[1]
        if not re.fullmatch(r'ses_[0-9a-f]{32}', session_id):
            raise HTTPException(404)
        file_sessions.add(session_id)
        return session_id

    @app.get('/internal/v2/sessions/{session_id}/files', dependencies=[Depends(authenticate)])
    def session_file(session_id: str, owner_id: str, path: str):
        if owner_id != OWNER:
            raise HTTPException(403)
        if session_id not in file_sessions or path not in FILE_ASSETS:
            raise HTTPException(404)
        asset, media_type = FILE_ASSETS[path]
        return {'content_base64': base64.b64encode(asset.read_bytes()).decode('ascii'), 'media_type': media_type}

    @app.get('/health')
    def health():
        return {'mock': True}

    @app.get('/__e2e__/requests')
    def requests():
        return dict(calls)

    @app.get('/__e2e__/assets/transformer-architecture.png')
    def image():
        return FileResponse(ASSET, media_type='image/png')

    @app.get('/__e2e__/assets/author-avatar.svg')
    def author_avatar():
        return FileResponse(ENTITY_ASSETS / 'author-avatar.svg', media_type='image/svg+xml')

    @app.get('/api/retrieval/fundings/search')
    def funding_candidates(q: str | None = None, limit: int = 20, offset: int = 0):
        candidate = dict(funding_id=FUNDING_CARD['entity_id'], name=FUNDING_CARD['title'],
                         **deepcopy(FUNDING_CARD['data']))
        matches = [candidate] if not q or q in candidate['name'] or q == candidate['funding_id'] else []
        return dict(results=matches[offset:offset + limit], query=q)

    @app.get('/api/retrieval/search/by-funding')
    def funding_papers(funding: str, top_k: int = 10):
        # A controlled, limited paper preview, not the full author-linked count.
        results = [deepcopy(PAPER_DETAIL)] if funding == FUNDING_CARD['title'] else []
        return dict(results=results[:top_k], total=len(results))

    @app.get('/api/v1/scholars/{scholar_id}')
    def scholar_profile(scholar_id: str):
        if scholar_id != AUTHOR_CARD['entity_id']:
            raise HTTPException(404)
        return dict(scholar_id=scholar_id, **{**deepcopy(AUTHOR_CARD['data']), 'avatar_path': None})

    @app.get('/api/v1/scholars/{scholar_id}/papers')
    def scholar_papers(scholar_id: str, limit: int = 20, offset: int = 0):
        if scholar_id != AUTHOR_CARD['entity_id']:
            raise HTTPException(404)
        return dict(items=[], total=0, limit=limit, offset=offset)

    @app.get('/__e2e__/paper-source')
    def paper_source():
        return HTMLResponse('<!doctype html><meta charset="utf-8"><meta name="citation_title" content="Attention Is All You Need">'
                            '<meta name="citation_abstract" content="A controlled external paper abstract."><h1>Attention Is All You Need</h1>'
                            '<p>预设外部论文页面，用于验证来源跳转，不调用真实外部服务。</p>')

    @app.get('/__e2e__/web-source')
    def web_source():
        return HTMLResponse('<!doctype html><meta charset="utf-8"><meta property="og:description" content="区分采样步数与单步计算的阅读指南。">'
                            '<h1>机器人策略推理开销阅读指南</h1><p>对比延迟时，请同时记录输入条件、采样步数和任务指标。</p>')

    @app.get('/api/kg/paper')
    def paper(paperId: str):
        # Recorded real ID/detail. Exercise production Knowledge routing/adapters
        # without requiring the external knowledge service during ordinary E2E.
        if paperId != PAPER_DETAIL['paper_id']:
            raise HTTPException(404)
        return deepcopy(PAPER_DETAIL)

    @app.get('/internal/v2/config', dependencies=[Depends(authenticate)])
    def config():
        return {'models': [{'value': 'mock/image-blocks', 'label': 'DeepSeek V4', 'provider': 'mock', 'enabled': True}],
                'default_model': 'mock/image-blocks', 'skills': []}

    @app.get('/internal/v2/tasks/{task_id}/runs', dependencies=[Depends(authenticate)])
    def task_runs(task_id: str, owner_id: str):
        if owner_id != OWNER:
            raise HTTPException(403)
        case_for(task_id, 'task_')
        return {'schema_version': 1, 'run_ids': ['run_' + task_id.removeprefix('task_')]}

    @app.get('/internal/v2/tasks/{task_id}', dependencies=[Depends(authenticate)])
    def task(task_id: str, owner_id: str):
        case_for(task_id, 'task_')
        return {'schema_version': 1, 'task_id': task_id, 'owner_id': owner_id,
                'status': 'completed', 'current_run_id': 'run_' + task_id.removeprefix('task_'), 'cancel_requested': False}

    @app.get('/internal/v2/runs/{run_id}', dependencies=[Depends(authenticate)])
    def run(run_id: str, owner_id: str):
        if owner_id != OWNER:
            raise HTTPException(403)
        case = case_for(run_id, 'run_')
        session_id = file_session(run_id) if case.startswith('file') else None
        task_id = 'task_' + run_id.removeprefix('run_')
        result = {'stop_reason': 'stop', 'final_text': final_text_fixture(case, session_id), 'final_reasoning': '',
                  'turns': 1, 'duration_ms': 1, 'prompt_tokens': 0, 'completion_tokens': 0,
                  'truncated': False, 'message': message_fixture(case, session_id=session_id)}
        return {'run_id': run_id, 'task_id': task_id, 'attempt': 1, 'status': 'completed',
                'created_at': NOW, 'started_at': NOW, 'completed_at': NOW, 'task_status': 'completed',
                'report': {'run_id': run_id, 'task_id': task_id, 'status': 'completed',
                           'result': result, 'usage': {}, 'error_code': None, 'error_message': None}}

    @app.get('/internal/v2/runs/{run_id}/events', dependencies=[Depends(authenticate)])
    def events(run_id: str, owner_id: str, after_seq: int = 0):
        if owner_id != OWNER:
            raise HTTPException(403)
        case = case_for(run_id, 'run_')
        session_id = file_session(run_id) if case.startswith('file') else None
        return {'events': [item for item in events_fixture(case, session_id=session_id) if item['seq'] > after_seq]}

    return app
