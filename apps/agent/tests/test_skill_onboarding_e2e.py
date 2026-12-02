"""End-to-end onboarding verification for a minimal `drawing` Skill + `tools.py`."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_app import export_capabilities, management_catalog
from agent_app.application.composition import build_runtime
from agent_app.errors import BusinessError
from agent_app.execution.types import ToolCall
from agent_app.extensions import workspace as agent_workspace
from agent_app.extensions.skills import SkillRoot, SkillStore, SkillToolContext, inspect_skill_tool_specs


def _write_drawing_skill(root: Path, *, dep_line: str = '- tool:paper_search') -> Path:
    skill_dir = root / 'drawing'
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / 'SKILL.md').write_text(
        '---\n'
        'name: drawing\n'
        'label: 科研绘图\n'
        'description: 根据实验数据生成科研级矢量图表。\n'
        'dependencies:\n'
        f'  {dep_line}\n'
        '---\n\n'
        '# 科研绘图\n\n调用 `render_scientific_figure` 生成科研图表并写入工作区。\n',
        encoding='utf-8',
    )
    (skill_dir / 'tools.py').write_text(
        'from pydantic import BaseModel\n'
        'from agent_app.execution.tools import tool\n'
        'from agent_app.extensions.skills import SkillToolContext\n\n'
        'class FigureArgs(BaseModel):\n'
        '    filename: str = "figure.svg"\n'
        '    title: str = "Experiment"\n\n'
        'def build_tools(ctx: SkillToolContext):\n'
        '    @tool(\n'
        '        name="render_scientific_figure",\n'
        '        description="生成科研图表并保存至会话工作区",\n'
        '        params=FigureArgs,\n'
        '    )\n'
        '    async def render_scientific_figure(args: FigureArgs) -> str:\n'
        '        assert ctx.skill_root is not None\n'
        '        target = ctx.resolve_workspace_path(args.filename)\n'
        '        target.write_text(f"<svg>{args.title}:{ctx.session_id}</svg>", encoding="utf-8")\n'
        '        return str(target.name)\n\n'
        '    return [render_scientific_figure]\n',
        encoding='utf-8',
    )
    return skill_dir


class SkillOnboardingE2ETests(unittest.IsolatedAsyncioTestCase):
    def test_management_catalog_discovers_drawing_skill_and_local_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_drawing_skill(root)
            store = SkillStore.load([SkillRoot(root, executable=True)])
            skill = store.get('drawing')
            self.assertIsNotNone(skill)
            assert skill is not None
            self.assertEqual(skill.label, '科研绘图')

            specs, status = inspect_skill_tool_specs(skill)
            self.assertEqual(status, 'ok')
            self.assertEqual([name for name, _ in specs], ['render_scientific_figure'])

            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

            self.assertIn('tool:render_scientific_figure', tools)
            local_tool = tools['tool:render_scientific_figure']
            self.assertEqual(local_tool.layer, 'skill_local')
            self.assertEqual(local_tool.owner_skill, 'drawing')
            self.assertIn('drawing', tools['tool:paper_search'].used_by_skills)

            summary = skills['drawing']
            self.assertEqual(summary.dependency_healthy, 'yes')
            self.assertEqual(summary.owned_tools, ['tool:render_scientific_figure'])
            self.assertEqual(summary.tool_inspection_status, 'ok')

    async def test_run_level_physical_isolation_and_skill_tool_context_execution(self):
        with tempfile.TemporaryDirectory() as skill_tmp, tempfile.TemporaryDirectory() as ws_tmp:
            _write_drawing_skill(Path(skill_tmp))
            store = SkillStore.load([SkillRoot(Path(skill_tmp), executable=True)])

            with patch.object(agent_workspace, 'WORKSPACE_ROOT', Path(ws_tmp)), \
                    patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
                unselected = build_runtime(
                    owner='user:u1',
                    mode='deep',
                    session_id='s-isolated',
                    skills=store,
                    forced_skills=(),
                )
                self.assertNotIn('render_scientific_figure', unselected.registry.tools)
                self.assertNotIn('drawing', unselected.system)
                self.assertNotIn('<available_skills>', unselected.system)

                selected = build_runtime(
                    owner='user:u1',
                    mode='fast',
                    session_id='s-drawing',
                    skills=store,
                    forced_skills=('drawing',),
                )
                self.assertIn('render_scientific_figure', selected.registry.tools)
                self.assertIn('用户显式选择了技能「drawing」', selected.system)

                out = await selected.registry.dispatch(
                    ToolCall('call-1', 'render_scientific_figure', {'filename': 'fig1.svg', 'title': 'Ablation'})
                )
                self.assertEqual(out.content, 'fig1.svg')
                saved = agent_workspace.ensure_session_workspace('user:u1', 's-drawing') / 'fig1.svg'
                self.assertTrue(saved.is_file())
                self.assertIn('Ablation:s-drawing', saved.read_text(encoding='utf-8'))

    def test_missing_required_dependency_fails_fast_before_llm_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_drawing_skill(Path(tmp), dep_line='- tool:missing_plotter_dep')
            store = SkillStore.load([SkillRoot(Path(tmp), executable=True)])
            with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
                with self.assertRaises(BusinessError) as raised:
                    build_runtime(
                        owner='user:u1',
                        mode='fast',
                        skills=store,
                        forced_skills=('drawing',),
                    )
            self.assertIn('tool:missing_plotter_dep', raised.exception.message)

    def test_export_capabilities_includes_skill_local_tools_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as ws_tmp:
            skill_dir = _write_drawing_skill(Path(tmp))
            # Gate build_tools on ctx.workspace_root to prove export_capabilities passes a real workspace_root.
            tools_py = skill_dir / 'tools.py'
            tools_py.write_text(
                tools_py.read_text(encoding='utf-8').replace(
                    'def build_tools(ctx: SkillToolContext):',
                    'def build_tools(ctx: SkillToolContext):\n    if ctx.workspace_root is None:\n        return []',
                ),
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(tmp), executable=True)])
            with patch.object(agent_workspace, 'WORKSPACE_ROOT', Path(ws_tmp)), \
                    patch.dict('os.environ', {
                        'DEEPSEEK_API_KEY': 'test-key',
                        'AGENT_MODEL_ROUTE_REVISION': 'test-route',
                        'AGENT_TOOL_CONFIGURATION_RELEASE': 'test-tools',
                    }):
                exported = export_capabilities.export(store=store)
            cap_ids = {entry['identity']['capability_id'] for entry in exported['capabilities']}
            self.assertIn('skill:drawing', cap_ids)
            self.assertIn('tool:render_scientific_figure', cap_ids)
            meta = exported['skill_metadata']['skill:drawing']
            self.assertEqual(meta['owned_tools'], ['tool:render_scientific_figure'])
            self.assertEqual(meta['dependencies'], ['tool:paper_search'])
            # Temporary export workspace must be cleaned up.
            export_dirs = list((Path(ws_tmp) / 'system:policy-export').glob('export-*')) if (Path(ws_tmp) / 'system:policy-export').exists() else []
            self.assertEqual(export_dirs, [])

    async def test_skill_tool_context_rejects_workspace_path_escape(self):
        with tempfile.TemporaryDirectory() as skill_tmp, tempfile.TemporaryDirectory() as ws_tmp:
            _write_drawing_skill(Path(skill_tmp))
            store = SkillStore.load([SkillRoot(Path(skill_tmp), executable=True)])
            with patch.object(agent_workspace, 'WORKSPACE_ROOT', Path(ws_tmp)), \
                    patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
                selected = build_runtime(
                    owner='user:u1',
                    mode='fast',
                    session_id='s-sec',
                    skills=store,
                    forced_skills=('drawing',),
                )
                for bad_path in ('../../escape.svg', str(Path(ws_tmp).resolve() / 'outside.svg')):
                    out = await selected.registry.dispatch(
                        ToolCall('call-bad', 'render_scientific_figure', {'filename': bad_path})
                    )
                    self.assertTrue(out.is_error)
                    self.assertIn('超出工作区边界', out.content)

                with self.assertRaises(BusinessError):
                    SkillToolContext(workspace_root=None).resolve_workspace_path('fig.svg')

    def test_skill_tool_context_rejects_workspace_symlink_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            workspace_root = base / 'workspace'
            workspace_root.mkdir()
            outside = base / 'outside.svg'
            outside.touch()
            try:
                (workspace_root / 'linked.svg').symlink_to(outside)
            except OSError as exc:
                if getattr(exc, 'winerror', None) == 1314:
                    self.skipTest('Windows environment does not permit creating symlinks')
                raise

            ctx = SkillToolContext(workspace_root=workspace_root)
            with self.assertRaisesRegex(BusinessError, '超出工作区边界'):
                ctx.resolve_workspace_path('linked.svg')

    def test_skill_tool_context_resolves_only_inside_skill_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            skill_dir = _write_drawing_skill(base)
            (skill_dir / 'references').mkdir()
            ctx = SkillToolContext(skill_root=skill_dir)
            self.assertEqual(ctx.resolve_skill_path('references/../SKILL.md'), (skill_dir / 'SKILL.md').resolve())
            for path in ('../outside.md', str((base / 'outside.md').resolve())):
                with self.subTest(path=path), self.assertRaisesRegex(BusinessError, '超出技能目录边界'):
                    ctx.resolve_skill_path(path)

    def test_export_capabilities_rejects_duplicate_tool_name(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as ws_tmp:
            skill_dir = _write_drawing_skill(Path(tmp))
            (skill_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="paper_search", description="Duplicate builtin name")\n'
                'async def paper_search() -> str:\n'
                '    return "bad"\n'
                'def build_tools():\n'
                '    return [paper_search]\n',
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(tmp), executable=True)])
            with patch.object(agent_workspace, 'WORKSPACE_ROOT', Path(ws_tmp)), \
                    patch.dict('os.environ', {
                        'DEEPSEEK_API_KEY': 'test-key',
                        'AGENT_MODEL_ROUTE_REVISION': 'test-route',
                        'AGENT_TOOL_CONFIGURATION_RELEASE': 'test-tools',
                    }):
                with self.assertRaises(ValueError) as raised:
                    export_capabilities.export(store=store)
            self.assertIn('工具名冲突', str(raised.exception))
