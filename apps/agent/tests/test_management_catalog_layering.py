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
            store = SkillStore.load([SkillRoot(Path(directory), executable=True)])
            with patch.object(management_catalog, 'default_store', return_value=store):
                skills = management_catalog.skill_catalog()

        skill = skills['bad-deps']
        self.assertEqual(skill.dependency_healthy, 'no')
        self.assertIsNotNone(skill.dependency_error)
        self.assertIsNone(skill.dependencies)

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


if __name__ == '__main__':
    unittest.main()
