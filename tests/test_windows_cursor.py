import unittest

from tests.test_lifecycle_apply import ApplyFixture
from htmod.config import CONFIG_DESTINATION, render_config
from htmod.lifecycle import Lifecycle
from htmod.manifest import Selection
from htmod.runner import materialize_data_bytes


WINDOWS_CURSOR_DESTINATION = "game/usr/windows_cursor.cfg"
WINDOWS_CURSOR_EXEC = b"exec windows_cursor.cfg\r\n"


class WindowsCursorManifestAndRendererTests(ApplyFixture):
    def test_manifest_owns_default_enabled_config_dependent_data(self):
        mod = self.release.mods["windows_cursor"]
        self.assertEqual(mod.kind, "data")
        self.assertTrue(mod.setup["default"])
        self.assertEqual(mod.requires, ("config", "windows_cursor_input"))
        self.assertEqual(mod.version, "0.3.6")
        self.assertEqual([record.destination for record in mod.files], [WINDOWS_CURSOR_DESTINATION])
        self.assertEqual(
            mod.source_path(mod.files[0]).read_bytes(),
            b'uset i_grabpointer "0"\r\n',
        )
        Selection(("config", "windows_cursor_input", "windows_cursor")).validate(self.release.mods)
        with self.assertRaisesRegex(Exception, "requires 'config'"):
            Selection(("windows_cursor",)).validate({
                key: value for key, value in self.release.mods.items() if key != "config"
            })

    def test_selected_renderer_appends_one_crlf_exec_and_preserves_sensitivity(self):
        template = self.release.mods["config"].source_path(
            self.release.mods["config"].files[0]
        ).read_bytes()
        existing = template.replace(
            b'uset m_sensitivity "0.500000"', b'uset m_sensitivity "0.25"',
        )
        selected = ("config", "windows_cursor")
        rendered = render_config(template, existing, selected)
        self.assertTrue(rendered.endswith(WINDOWS_CURSOR_EXEC))
        self.assertEqual(rendered.count(b"exec windows_cursor.cfg"), 1)
        self.assertEqual(rendered.count(b"\n"), rendered.count(b"\r\n"))
        self.assertIn(b'uset m_sensitivity "0.250000"', rendered)
        self.assertEqual(render_config(template, rendered, selected), rendered)

    def test_unselected_and_malformed_existing_content_cannot_leak_exec_lines(self):
        template = self.release.mods["config"].source_path(
            self.release.mods["config"].files[0]
        ).read_bytes()
        malformed = (
            b"not a config\r\n"
            b"exec windows_cursor.cfg\n"
            b"exec windows_cursor.cfg\r\n"
        )
        selected = render_config(template, malformed, ("config", "windows_cursor"))
        self.assertIn(b'uset m_sensitivity "0.500000"', selected)
        self.assertEqual(selected.count(b"exec windows_cursor.cfg"), 1)
        self.assertEqual(selected.count(b"\n"), selected.count(b"\r\n"))
        unselected = render_config(template, selected, ("config",))
        self.assertNotIn(b"exec windows_cursor.cfg", unselected)
        self.assertEqual(unselected, template)

    def test_materialization_uses_actual_selection_for_both_owned_files(self):
        selected = materialize_data_bytes(self.release, ("config", "windows_cursor"))
        self.assertIn(WINDOWS_CURSOR_DESTINATION, selected["windows_cursor"])
        self.assertEqual(selected["config"][CONFIG_DESTINATION].count(WINDOWS_CURSOR_EXEC), 1)
        unselected = materialize_data_bytes(self.release, ("config",))
        self.assertNotIn(WINDOWS_CURSOR_EXEC, unselected["config"][CONFIG_DESTINATION])
        self.assertEqual(unselected["windows_cursor"][WINDOWS_CURSOR_DESTINATION], b'uset i_grabpointer "0"\r\n')


class WindowsCursorLifecycleTests(ApplyFixture):
    def setUp(self):
        super().setUp()
        self.write_target("game/sys/game.dll", self.game_variants["0000"])
        self.write_target("sys/dx8.dll", self.dx8["stock"])

    def service(self):
        return Lifecycle(self.release, self.game, self.catalog)

    def generations(self):
        root = self.game / ".htmod/backups"
        if not root.exists():
            return []
        return sorted(path for path in root.iterdir() if path.is_dir())

    def incoming_config(self, value="0.25"):
        return self.release.mods["config"].source_path(
            self.release.mods["config"].files[0]
        ).read_bytes().replace(
            b'uset m_sensitivity "0.500000"',
            f'uset m_sensitivity "{value}"'.encode("ascii"),
        ).replace(b'uset s_music_volume "1.0"', b'uset s_music_volume "0.125"')

    def test_selected_apply_status_noop_and_whole_removal_restore_exact_incoming(self):
        original = self.incoming_config()
        self.write_target(CONFIG_DESTINATION, original)
        result = self.service().apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        config = (self.game / CONFIG_DESTINATION).read_bytes()
        self.assertEqual(config.count(WINDOWS_CURSOR_EXEC), 1)
        self.assertIn(b'uset m_sensitivity "0.250000"', config)
        self.assertEqual(
            (self.game / WINDOWS_CURSOR_DESTINATION).read_bytes(),
            b'uset i_grabpointer "0"\r\n',
        )
        report = self.status()
        self.assertEqual(self.component(report, "config").state, "matching")
        self.assertEqual(self.component(report, "windows_cursor").state, "matching")
        self.assertTrue(self.plan(("windows_cursor",)).no_op)
        self.assertTrue(self.service().apply(requested=("windows_cursor",)).no_op)
        self.assertEqual(len(self.generations()), 1)
        removed = self.service().remove(all=True)
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertEqual((self.game / CONFIG_DESTINATION).read_bytes(), original)
        self.assertFalse((self.game / WINDOWS_CURSOR_DESTINATION).exists())

    def test_unselected_config_is_noop_without_exec_or_component_file(self):
        self.write_target("prism3d.exe", (self.payload / "prism3d-stock.exe").read_bytes())
        self.write_target("game/sys/game.dll", self.game_variants["0000"])
        self.write_target("sys/dx8.dll", self.dx8["stock"])
        self.write_data(("config",))
        self.assertNotIn(WINDOWS_CURSOR_EXEC, (self.game / CONFIG_DESTINATION).read_bytes())
        self.assertFalse((self.game / WINDOWS_CURSOR_DESTINATION).exists())
        self.assertEqual(self.component(self.status(), "config").state, "matching")
        self.assertTrue(self.plan(("config",)).no_op)
        self.assertTrue(self.service().apply(requested=("config",)).no_op)
        self.assertEqual(self.generations(), [])

    def test_selective_removal_retains_config_without_dangling_exec_and_history_restores(self):
        original = self.incoming_config()
        self.write_target(CONFIG_DESTINATION, original)
        installed = self.service().apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(installed.status, "installed", installed.errors)
        selected_config = (self.game / CONFIG_DESTINATION).read_bytes()

        plan = self.service().remove(requested=("windows_cursor",), dry_run=True)
        self.assertIn("config", plan.retained)
        self.assertFalse(plan.no_op)
        removed = self.service().remove(requested=("windows_cursor",))
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertFalse((self.game / WINDOWS_CURSOR_DESTINATION).exists())
        retained_config = (self.game / CONFIG_DESTINATION).read_bytes()
        self.assertNotIn(b"exec windows_cursor.cfg", retained_config)
        self.assertIn(b'uset m_sensitivity "0.250000"', retained_config)
        self.assertEqual(self.component(self.status(), "config").state, "matching")
        self.assertTrue(self.plan(("config",)).no_op)

        restored = self.service().remove(all=True)
        self.assertEqual(restored.status, "removed", restored.errors)
        self.assertEqual((self.game / CONFIG_DESTINATION).read_bytes(), original)
        self.assertNotEqual(original, selected_config)

    def test_exact_deselection_deletes_component_then_noops_and_restores_history(self):
        original = self.incoming_config()
        self.write_target(CONFIG_DESTINATION, original)
        self.write_target("prism3d.exe", (self.payload / "prism3d-stock.exe").read_bytes())
        self.write_target("game/sys/game.dll", self.game_variants["0000"])
        self.write_target("sys/dx8.dll", self.dx8["stock"])
        selected = self.service().apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(selected.status, "installed", selected.errors)
        selected_config = (self.game / CONFIG_DESTINATION).read_bytes()
        self.assertEqual(selected_config.count(WINDOWS_CURSOR_EXEC), 1)

        plan = self.plan(("config",), exact=True)
        deletion = next(
            change for change in plan.data_changes
            if change.path == WINDOWS_CURSOR_DESTINATION
        )
        self.assertEqual(deletion.action, "delete")
        deselected = self.service().apply(plan=plan)
        self.assertEqual(deselected.status, "installed", deselected.errors)
        self.assertFalse((self.game / WINDOWS_CURSOR_DESTINATION).exists())
        self.assertNotIn(b"exec windows_cursor.cfg", (self.game / CONFIG_DESTINATION).read_bytes())
        self.assertTrue(self.plan(("config",), exact=True).no_op)
        generations = len(self.generations())
        self.assertTrue(self.service().apply(requested=("config",), exact=True).no_op)
        self.assertEqual(len(self.generations()), generations)

        removed = self.service().remove(all=True)
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertEqual((self.game / CONFIG_DESTINATION).read_bytes(), original)
        self.assertFalse((self.game / WINDOWS_CURSOR_DESTINATION).exists())

    def test_exact_deselection_preserves_modified_unselected_data_as_noop(self):
        self.write_target("prism3d.exe", (self.payload / "prism3d-stock.exe").read_bytes())
        self.write_target("game/sys/game.dll", self.game_variants["0000"])
        self.write_target("sys/dx8.dll", self.dx8["stock"])
        self.service().apply(requested=("windows_cursor",), exact=True)
        modified = b"user-owned cursor settings\r\n"
        self.write_target(WINDOWS_CURSOR_DESTINATION, modified)

        plan = self.plan(("config",), exact=True)
        skipped = next(
            change for change in plan.data_changes
            if change.path == WINDOWS_CURSOR_DESTINATION
        )
        self.assertEqual(skipped.action, "skip_modified")
        result = self.service().apply(requested=("config",), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        self.assertEqual((self.game / WINDOWS_CURSOR_DESTINATION).read_bytes(), modified)
        self.assertNotIn(b"exec windows_cursor.cfg", (self.game / CONFIG_DESTINATION).read_bytes())
        self.assertTrue(self.plan(("config",), exact=True).no_op)

    def test_malformed_existing_config_uses_default_and_restores_exact_bytes(self):
        original = b"malformed\r\nexec windows_cursor.cfg\nexec windows_cursor.cfg\r\n"
        self.write_target(CONFIG_DESTINATION, original)
        result = self.service().apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        config = (self.game / CONFIG_DESTINATION).read_bytes()
        self.assertIn(b'uset m_sensitivity "0.500000"', config)
        self.assertEqual(config.count(WINDOWS_CURSOR_EXEC), 1)
        self.assertNotIn(b"exec windows_cursor.cfg\n", config)
        removed = self.service().remove(all=True)
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertEqual((self.game / CONFIG_DESTINATION).read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
