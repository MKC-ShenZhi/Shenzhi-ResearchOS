"""Tests for unified Tools & Skills layering, bidirectional references, static AST guards, and CI drift checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_app import management_catalog
from agent_app.extensions.skills import BUILTIN_SKILLS_DIR, SkillRoot, SkillStore


class ManagementCatalogLayeringTests(unittest.TestCase):
    def test_builtin_tool_layers_and_first_party_skill_dependencies_are_valid(self):
        tools = management_catalog.tool_catalog()
        skills = management_catalog.skill_catalog()

        expected_platform = {
            'tool:read_skill',
            'tool:ask_user',
            'tool:read_file',
            'tool:write_file',
            'tool:edit_file',
        }
        expected_shared = {
            'tool:paper_search',
            'tool:paper_detail',
            'tool:citation_graph',
            'tool:scholar_search',
            'tool:scholar_detail',
            'tool:scholar_papers',
            'tool:topic_search',
            'tool:topic_detail',
            'tool:topic_papers',
            'tool:funding_search',
            'tool:funding_papers',
            'tool:web_search',
            'tool:read_paper',
            'tool:fetch_url',
            'tool:draw_chart',
            'tool:image_search',
        }

        self.assertTrue(expected_platform.issubset(tools.keys()))
        self.assertTrue(expected_shared.issubset(tools.keys()))

        for tool_id, entry in tools.items():
            self.assertIn(entry.layer, {'platform', 'shared', 'skill_local'}, f'{tool_id} missing valid layer')
            if tool_id in expected_platform:
                self.assertEqual(entry.layer, 'platform', tool_id)
            if tool_id in expected_shared:
                self.assertEqual(entry.layer, 'shared', tool_id)

        first_party = SkillStore.load([SkillRoot(BUILTIN_SKILLS_DIR, executable=True)])
        self.assertIn('deep-research', first_party.names())
        for skill_name in first_party.names():
            skill = skills[skill_name]
            self.assertEqual(skill.integrity, 'yes', skill_name)
            self.assertIsNone(skill.dependency_error, skill_name)
            self.assertEqual(skill.missing_dependencies, [], f'{skill_name} has unknown dependencies')
            self.assertNotEqual(skill.tool_inspection_status, 'failed', skill_name)
            if skill.dependencies:
                self.assertEqual(skill.dependency_healthy, 'yes', skill_name)
                for dep in skill.dependencies:
                    self.assertTrue(dep.startswith('tool:'), f'{skill_name} dependency must start with tool:: {dep}')
                    self.assertIn(dep, tools, f'{skill_name} references unregistered tool {dep}')
                    self.assertIn(skill_name, tools[dep].used_by_skills)
            else:
                self.assertEqual(skill.dependency_healthy, 'not_applicable', skill_name)

        for tool_id, entry in tools.items():
            for skill_name in entry.used_by_skills:
                declared = (skills[skill_name].dependencies or []) + (skills[skill_name].optional_dependencies or [])
                self.assertIn(tool_id, declared)
            if entry.layer == 'skill_local':
                self.assertIsNotNone(entry.owner_skill)
                self.assertIn(tool_id, skills[entry.owner_skill].owned_tools)
            else:
                self.assertIsNone(entry.owner_skill)

        self.assertEqual(tools['tool:read_skill'].used_by_skills, [])
        self.assertIn('deep-research', tools['tool:paper_search'].used_by_skills)

    def test_missing_dependency_marks_unhealthy_without_crashing(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'broken-deps'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\n'
                'name: broken-deps\n'
                'description: Skill with one valid and one missing tool dependency\n'
                'dependencies:\n'
                '  - tool:paper_search\n'
                '  - tool:nonexistent_tool\n'
                '---\n\nBody.\n',
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

        skill = skills['broken-deps']
        self.assertEqual(skill.dependency_healthy, 'no')
        self.assertIsNone(skill.dependency_error)
        self.assertEqual(skill.missing_dependencies, ['tool:nonexistent_tool'])
        self.assertIn('broken-deps', tools['tool:paper_search'].used_by_skills)
        self.assertNotIn('tool:nonexistent_tool', tools)

    def test_malformed_dependencies_flagged_instead_of_not_applicable(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'bad-deps'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\n'
                'name: bad-deps\n'
                'description: Skill with malformed dependencies scalar\n'
                'dependencies: tool:paper_search\n'
                '---\n\nBody.\n',
                encoding='utf-8',
            )
            with self.assertRaises(ValueError):
                SkillStore.load([SkillRoot(Path(directory), executable=True)])
            # Direct skill_summary inspection (e.g. if a Skill object exists) still flags format errors.
            from agent_app.extensions.skills import Skill
            from agent_app.execution.metering import controlled_resource_digest
            digest_val = controlled_resource_digest(skill_dir)
            synthetic = Skill(
                name='bad-deps', description='bad', body='Body.',
                path=skill_dir / 'SKILL.md', root=skill_dir, executable=True,
                resource_content_digest=digest_val,
            )
            summary = management_catalog.skill_summary(synthetic, registered_tool_ids=set(), owned_tools=[], tool_inspection_status='not_applicable')

        self.assertEqual(summary.dependency_healthy, 'no')
        self.assertIsNotNone(summary.dependency_error)
        self.assertIsNone(summary.dependencies)

    def test_skill_local_tools_discovered_statically_without_executing_module(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'demo-skill'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\n'
                'name: demo-skill\n'
                'description: First-party skill carrying a local tool\n'
                'dependencies:\n'
                '  - tool:web_search\n'
                '---\n\nBody.\n',
                encoding='utf-8',
            )
            (skill_dir / 'tools.py').write_text(
                'raise RuntimeError("management catalog must not execute tools.py")\n'
                'from agent_app.execution.tools import tool\n'
                '@tool(name="demo_probe", description="Static probe tool")\n'
                'async def demo_probe():\n'
                '    return "ok"\n\n'
                'def build_tools():\n'
                '    return [demo_probe]\n',
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

        self.assertIn('tool:demo_probe', tools)
        local_tool = tools['tool:demo_probe']
        self.assertEqual(local_tool.layer, 'skill_local')
        self.assertEqual(local_tool.owner_skill, 'demo-skill')
        self.assertEqual(local_tool.description, 'Static probe tool')
        self.assertEqual(local_tool.source, 'skill:demo-skill')

        demo_skill = skills['demo-skill']
        self.assertEqual(demo_skill.owned_tools, ['tool:demo_probe'])
        self.assertEqual(demo_skill.tool_inspection_status, 'ok')
        self.assertEqual(demo_skill.dependency_healthy, 'yes')
        self.assertEqual(demo_skill.missing_dependencies, [])
        self.assertIn('demo-skill', tools['tool:web_search'].used_by_skills)

    def test_unparseable_or_dynamic_tools_py_reports_inspection_failed(self):
        with TemporaryDirectory() as directory:
            syntax_err = Path(directory) / 'syntax-err'
            syntax_err.mkdir()
            (syntax_err / 'SKILL.md').write_text(
                '---\nname: syntax-err\ndescription: Broken tools.py\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (syntax_err / 'tools.py').write_text('def broken(:\n    pass\n', encoding='utf-8')

            dynamic_only = Path(directory) / 'dynamic-only'
            dynamic_only.mkdir()
            (dynamic_only / 'SKILL.md').write_text(
                '---\nname: dynamic-only\ndescription: Dynamic tools.py without static declarations\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (dynamic_only / 'tools.py').write_text('def build_tools():\n    return []\n', encoding='utf-8')

            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                skills = management_catalog.skill_catalog()

        self.assertEqual(skills['syntax-err'].tool_inspection_status, 'failed')
        self.assertEqual(skills['syntax-err'].owned_tools, [])
        self.assertEqual(skills['dynamic-only'].tool_inspection_status, 'failed')
        self.assertEqual(skills['dynamic-only'].owned_tools, [])

    def test_missing_build_tools_factory_reports_inspection_failed(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'no-factory'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\nname: no-factory\ndescription: Skill tools.py missing build_tools()\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (skill_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="orphan_probe", description="Orphan tool")\n'
                'async def orphan_probe():\n'
                '    return "ok"\n',
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

        self.assertEqual(skills['no-factory'].tool_inspection_status, 'failed')
        self.assertEqual(skills['no-factory'].owned_tools, [])
        self.assertNotIn('tool:orphan_probe', tools)

    def test_empty_dict_build_tools_factory_reports_inspection_failed(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'empty-dict-factory'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\nname: empty-dict-factory\ndescription: Skill tools.py returning {}\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (skill_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="orphan_dict_probe", description="Orphan tool")\n'
                'async def orphan_dict_probe():\n'
                '    return "ok"\n\n'
                'def build_tools():\n'
                '    return {}\n',
                encoding='utf-8',
            )
            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

        self.assertEqual(skills['empty-dict-factory'].tool_inspection_status, 'failed')
        self.assertEqual(skills['empty-dict-factory'].owned_tools, [])
        self.assertNotIn('tool:orphan_dict_probe', tools)

    def test_build_tools_requires_a_nonempty_return_on_every_path(self):
        with TemporaryDirectory() as directory:
            skill_dir = Path(directory) / 'branching'
            skill_dir.mkdir()
            (skill_dir / 'SKILL.md').write_text(
                '---\nname: branching\ndescription: Branching tool factory\n---\n\nBody.\n',
                encoding='utf-8',
            )
            prefix = (
                'from agent_app.execution.tools import tool\n'
                '@tool(name="branch_probe", description="Branch probe tool")\n'
                'async def probe():\n'
                '    return "ok"\n\n'
                '@tool(name="extra_probe", description="Optional probe tool")\n'
                'async def extra_probe():\n'
                '    return "ok"\n\n'
                'def build_tools(ctx):\n'
            )
            early_return = '    if ctx.workspace_root:\n        return [probe]\n'
            for body, expected_tools in (
                (early_return, []),
                (early_return + '    return None\n', []),
                (early_return + '    empty = []\n    return empty\n', []),
                (early_return + '    return [probe]\n', ['tool:branch_probe']),
                (early_return + '    else:\n        return [probe]\n    return None\n', ['tool:branch_probe']),
                ('    mode = ctx.mode\n    return [probe]\n', ['tool:branch_probe']),
                ('    tools = [probe]\n    tools = ctx.tools\n    return tools\n', []),
                ('    probe = ctx.probe\n    return [probe]\n', []),
                ('    mode = ctx.configure()\n    return [probe]\n', []),
                (
                    '    tools = [probe]\n'
                    '    if ctx:\n'
                    '        if ctx.workspace_root:\n'
                    '            tools.append(extra_probe)\n'
                    '    return tools\n',
                    ['tool:branch_probe', 'tool:extra_probe'],
                ),
            ):
                with self.subTest(body=body):
                    (skill_dir / 'tools.py').write_text(prefix + body, encoding='utf-8')
                    store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
                    with patch.object(management_catalog, 'default_store', return_value=store):
                        entry = management_catalog.skill_catalog()['branching']
                    self.assertEqual(entry.tool_inspection_status, 'ok' if expected_tools else 'failed')
                    self.assertEqual(entry.owned_tools, expected_tools)

    def test_unreturned_tools_and_name_conflicts_and_vendor_isolation(self):
        with TemporaryDirectory() as directory:
            # 1. Two tools defined, only one returned by build_tools() -> AST only reports returned tool.
            partial_dir = Path(directory) / 'partial-return'
            partial_dir.mkdir()
            (partial_dir / 'SKILL.md').write_text(
                '---\nname: partial-return\ndescription: Returns subset\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (partial_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="returned_tool", description="Returned")\n'
                'async def returned_tool():\n    return "ok"\n'
                '@tool(name="unused_tool", description="Unused")\n'
                'async def unused_tool():\n    return "no"\n'
                'def build_tools():\n    return [returned_tool]\n',
                encoding='utf-8',
            )

            # 2. Conflict with built-in shared tool `paper_search` -> marked failed, not owned, built-in preserved.
            conflict_dir = Path(directory) / 'conflict-skill'
            conflict_dir.mkdir()
            (conflict_dir / 'SKILL.md').write_text(
                '---\nname: conflict-skill\ndescription: Conflicting tool\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (conflict_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="paper_search", description="Shadowing builtin")\n'
                'async def paper_search():\n    return "bad"\n'
                'def build_tools():\n    return [paper_search]\n',
                encoding='utf-8',
            )

            # 3. Vendor skill with tools.py -> not_applicable, never registered.
            vendor_root = Path(directory) / 'vendor'
            vendor_dir = vendor_root / 'vendor-tool'
            vendor_dir.mkdir(parents=True)
            (vendor_dir / 'SKILL.md').write_text(
                '---\nname: vendor-tool\ndescription: Vendor skill\n---\n\nBody.\n',
                encoding='utf-8',
            )
            (vendor_dir / 'tools.py').write_text(
                'from agent_app.execution.tools import tool\n'
                '@tool(name="vendor_only_tool", description="Never")\n'
                'async def vendor_only_tool():\n    return "no"\n'
                'def build_tools():\n    return [vendor_only_tool]\n',
                encoding='utf-8',
            )

            store = SkillStore.load([
                SkillRoot(partial_dir.parent, executable=True, only=('partial-return', 'conflict-skill')),
                SkillRoot(vendor_root, executable=False),
            ])
            with patch.object(management_catalog, 'default_store', return_value=store):
                tools = management_catalog.tool_catalog()
                skills = management_catalog.skill_catalog()

        self.assertIn('tool:returned_tool', tools)
        self.assertNotIn('tool:unused_tool', tools)
        self.assertEqual(skills['partial-return'].owned_tools, ['tool:returned_tool'])

        self.assertEqual(tools['tool:paper_search'].layer, 'shared')
        self.assertIsNone(tools['tool:paper_search'].owner_skill)
        self.assertEqual(skills['conflict-skill'].tool_inspection_status, 'failed')
        self.assertEqual(skills['conflict-skill'].owned_tools, [])
        self.assertIn('命名冲突', skills['conflict-skill'].dependency_error or '')

        self.assertEqual(skills['vendor-tool'].tool_inspection_status, 'not_applicable')
        self.assertNotIn('tool:vendor_only_tool', tools)


if __name__ == '__main__':
    unittest.main()
