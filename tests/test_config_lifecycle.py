import shutil
import unittest

from tests.test_lifecycle_apply import ApplyFixture
from htmod.errors import PatchError
from htmod.lifecycle import Lifecycle


class ConfigLifecycleTests(ApplyFixture):
    def service(self):
        return Lifecycle(self.release, self.game, self.catalog)

    def generations(self):
        root = self.game / ".htmod/backups"
        if not root.exists():
            return []
        return sorted(path for path in root.iterdir() if path.is_dir())

    def config_bytes(self, value):
        content = self.data_bytes["config"]["game/usr/config.cfg"]
        return content.replace(
            b'uset m_sensitivity "1.000000"',
            f'uset m_sensitivity "{value}"'.encode("ascii"),
        ).replace(
            b'uset m_sensitivity "0.500000"',
            f'uset m_sensitivity "{value}"'.encode("ascii"),
        )

    def install_current_data(self, value):
        self.write_target("game/sys/game.dll", self.game_variants["11111"])
        self.write_target("sys/dx8.dll", self.dx8["vsync"])
        self.write_data()
        self.write_target("game/usr/config.cfg", self.config_bytes(value))

    def test_valid_existing_sensitivity_status_plan_and_apply_are_noop(self):
        self.install_current_data("0.250000")
        report = self.status()
        config = self.component(report, "config")
        status = next(item for item in config.files if item.path == "game/usr/config.cfg")
        self.assertEqual(status.state, "matching")
        self.assertEqual(status.expected_sha256, status.actual_sha256)
        self.assertTrue(self.plan(("config",)).no_op)
        result = self.service().apply(requested=("config",))
        self.assertEqual(result.status, "no_op")
        self.assertEqual(len(self.generations()), 0)

    def test_valid_noncanonical_value_is_canonicalized_once_then_noop(self):
        self.install_current_data("0.25")
        plan = self.plan(("config",))
        change = next(item for item in plan.data_changes if item.path == "game/usr/config.cfg")
        result = self.service().apply(plan=plan)
        self.assertEqual(result.status, "installed", result.errors)
        content = (self.game / change.path).read_bytes()
        self.assertIn(b'uset m_sensitivity "0.250000"', content)
        from tests.test_lifecycle import sha256
        self.assertEqual(change.expected_sha256, sha256(content))
        self.assertTrue(self.plan(("config",)).no_op)
        self.assertTrue(self.service().apply(requested=("config",)).no_op)

    def test_missing_and_malformed_values_use_fresh_default(self):
        for value in ("missing", "nan", "inf", "-1", "exec quit"):
            with self.subTest(value=value):
                shutil.rmtree(self.game)
                self.game.mkdir()
                self.write_target("prism3d.exe", (self.payload / "prism3d-cap_cursor.exe").read_bytes())
                if value != "missing":
                    self.write_target("game/usr/config.cfg", self.config_bytes(value))
                result = self.service().apply(requested=("config",))
                self.assertEqual(result.status, "installed", result.errors)
                self.assertIn(
                    b'uset m_sensitivity "0.500000"',
                    (self.game / "game/usr/config.cfg").read_bytes(),
                )

    def test_unreadable_config_is_rejected_before_plan_or_mutation(self):
        original = self.config_bytes("0.25")
        self.write_target("game/usr/config.cfg", original)
        config = self.game / "game/usr/config.cfg"
        before = self.tree_hashes()
        config.chmod(0)
        try:
            with self.assertRaisesRegex(PatchError, "cannot read|cannot inspect"):
                self.status()
            with self.assertRaisesRegex(PatchError, "cannot read|cannot inspect"):
                self.plan(("config",))
            with self.assertRaisesRegex(PatchError, "cannot read|cannot inspect"):
                self.service().apply(requested=("config",))
        finally:
            config.chmod(0o600)
        self.assertEqual(self.tree_hashes(), before)
        self.assertEqual(config.read_bytes(), original)

    def test_only_sensitivity_is_preserved_and_remove_restores_exact_incoming_bytes(self):
        original = self.config_bytes("0.25").replace(
            b'uset s_music_volume "1.0"', b'uset s_music_volume "0.125"',
        )
        self.write_target("game/usr/config.cfg", original)
        result = self.service().apply(requested=("config",))
        self.assertEqual(result.status, "installed", result.errors)
        content = (self.game / "game/usr/config.cfg").read_bytes()
        self.assertIn(b'uset m_sensitivity "0.250000"', content)
        self.assertIn(b'uset s_music_volume "1.0"', content)
        removed = self.service().remove(all=True)
        self.assertEqual(removed.status, "removed")
        self.assertEqual((self.game / "game/usr/config.cfg").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
