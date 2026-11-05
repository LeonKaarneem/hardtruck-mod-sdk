import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))

from htmod import load_release
from htmod.runner import materialize_data_bytes


def sensitivity_template(template, *args):
    value = args[-1]
    return template.replace(
        b'uset m_sensitivity "1.000000"', value,
    ).replace(
        b'uset m_sensitivity "0.500000"', value,
    )


class ConfigRendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = load_release(ROOT)
        cls.template = cls.release.mods["config"].source_path(
            cls.release.mods["config"].files[0]
        ).read_bytes()
        try:
            from htmod import config as config_module
        except ImportError as error:
            raise AssertionError(f"shared config renderer import failed: {error}")
        cls.config_module = config_module

    def render(self, existing=None):
        return self.config_module.render_config(self.template, existing)

    def test_shipped_default_is_canonical_half_without_a_game_directory(self):
        content = materialize_data_bytes(self.release, ("config",))["config"]["game/usr/config.cfg"]
        self.assertIn(b'uset m_sensitivity "0.500000"', content)
        self.assertNotIn(b'uset m_sensitivity "1.000000"', content)

    def test_valid_existing_values_are_preserved_with_six_decimal_formatting(self):
        for value, expected in (
            ("0", "0.000000"),
            ("0.25", "0.250000"),
            ("+2.5", "2.500000"),
            ("1e-3", "0.001000"),
            ("-0.0", "0.000000"),
        ):
            with self.subTest(value=value):
                existing = sensitivity_template(self.template,
                    b'uset m_sensitivity "1.000000"',
                    f'uset m_sensitivity "{value}"'.encode("ascii"),
                )
                content = self.render(existing)
                self.assertIn(f'uset m_sensitivity "{expected}"'.encode("ascii"), content)

    def test_missing_malformed_nonfinite_negative_and_duplicate_use_default(self):
        malformed = (
            None,
            b"not a config",
            sensitivity_template(self.template,b'uset m_sensitivity "1.000000"', b'uset m_sensitivity "nan"'),
            sensitivity_template(self.template,b'uset m_sensitivity "1.000000"', b'uset m_sensitivity "inf"'),
            sensitivity_template(self.template,b'uset m_sensitivity "1.000000"', b'uset m_sensitivity "-1"'),
            sensitivity_template(self.template,b'uset m_sensitivity "1.000000"', b'uset m_sensitivity "exec quit"'),
            self.template + b'uset m_sensitivity "2.000000"\n',
        )
        for existing in malformed:
            with self.subTest(existing=existing):
                self.assertIn(b'uset m_sensitivity "0.500000"', self.render(existing))

    def test_only_sensitivity_is_preserved_from_existing_config(self):
        existing = sensitivity_template(self.template,
            b'uset m_sensitivity "1.000000"', b'uset m_sensitivity "0.25"',
        ).replace(b'uset s_music_volume "1.0"', b'uset s_music_volume "0.125"')
        content = self.render(existing)
        self.assertIn(b'uset m_sensitivity "0.250000"', content)
        self.assertIn(b'uset s_music_volume "1.0"', content)
        self.assertNotIn(b'uset s_music_volume "0.125"', content)
        self.assertEqual(content.count(b"\n"), self.template.count(b"\n"))


class ConfigCliTests(unittest.TestCase):
    def run_render(self, output, game=None, mods=()):
        arguments = [
            sys.executable,
            str(ROOT / "tools/htmod.py"),
            "--root",
            str(ROOT),
            "render-config",
            "--output-dir",
            str(output),
        ]
        if game is not None:
            arguments += ["--game-dir", str(game)]
        for mod_id in mods:
            arguments += ["--mod", mod_id]
        return subprocess.run(arguments, text=True, capture_output=True, timeout=30)

    def test_selected_and_unselected_rendering_use_actual_membership_and_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for selected in (False, True):
                with self.subTest(selected=selected):
                    output = root / str(selected)
                    mods = ("config", "windows_cursor_input", "windows_cursor") if selected else ("config",)
                    result = self.run_render(output, mods=mods)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    content = (output / "game/usr/config.cfg").read_bytes()
                    self.assertEqual(
                        content.count(b"exec windows_cursor.cfg\r\n"),
                        1 if selected else 0,
                    )
                    self.assertNotIn(b"exec windows_cursor.cfg\n", content)
                    self.assertFalse((output / "game/usr/windows_cursor.cfg").exists())
                    digest = hashlib.sha256(content).hexdigest()
                    self.assertEqual(result.stdout.strip(), f"game/usr/config.cfg: {digest}")
                    rerun = self.run_render(output, mods=mods)
                    self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
                    self.assertEqual((output / "game/usr/config.cfg").read_bytes(), content)

    def test_render_without_game_emits_default_and_actual_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "output"
            result = self.run_render(output)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            content = (output / "game/usr/config.cfg").read_bytes()
            self.assertIn(b'uset m_sensitivity "0.500000"', content)
            digest = hashlib.sha256(content).hexdigest()
            self.assertEqual(result.stdout.strip(), f"game/usr/config.cfg: {digest}")

    def test_render_uses_existing_config_only_for_sensitivity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game = root / "game"
            config = game / "game/usr/config.cfg"
            config.parent.mkdir(parents=True)
            template = load_release(ROOT).mods["config"].source_path(
                load_release(ROOT).mods["config"].files[0]
            ).read_bytes()
            config.write_bytes(sensitivity_template(
                template, b'uset m_sensitivity "0.25"',
            ).replace(b'uset s_music_volume "1.0"', b'uset s_music_volume "0.125"'))
            output = root / "output"
            result = self.run_render(output, game)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            content = (output / "game/usr/config.cfg").read_bytes()
            self.assertIn(b'uset m_sensitivity "0.250000"', content)
            self.assertIn(b'uset s_music_volume "1.0"', content)
            digest = hashlib.sha256(content).hexdigest()
            self.assertEqual(result.stdout.strip(), f"game/usr/config.cfg: {digest}")

    def test_unreadable_existing_config_is_rejected_without_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game = root / "game"
            config = game / "game/usr/config.cfg"
            config.parent.mkdir(parents=True)
            original = b"unreadable"
            config.write_bytes(original)
            output = root / "output"
            config.chmod(0)
            try:
                result = self.run_render(output, game)
            finally:
                config.chmod(0o600)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("error", result.stderr.casefold())
            self.assertFalse((output / "game/usr/config.cfg").exists())
            self.assertEqual(config.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
