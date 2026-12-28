"""Flutter Material API compatibility is scoped to the temporary Debug snapshot."""
import base64
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from studio import build
from studio.common import read, save

MATERIAL = "import 'package:flutter/material.dart';\n"
SOURCE = (MATERIAL + """// 主题
final theme = ThemeData(
  cardTheme: const CardTheme(elevation: 1),
  dialogTheme: /* retain */ DialogTheme(shape: RoundedRectangleBorder()),
  appBarTheme: AppBarTheme(),
);
""").replace("\n", "\r\n").encode()
UPDATED = SOURCE.replace(b"CardTheme(", b"CardThemeData(").replace(b"DialogTheme(", b"DialogThemeData(")
PATH = "lib/styles/themes.dart"


class ThemeCompatibility(unittest.TestCase):
    def test_final_gradle_missing_platform_replaces_obsolete_network_error(self):
        with TemporaryDirectory() as folder:
            log = Path(folder) / "build.log"
            log.write_text("* What went wrong:\nRead timed out\n* Try:\n"
                           "Retrying Gradle Build: #1\n* What went wrong:\n"
                           "Could not determine the dependencies of task ':media:generateDebugRFile'.\n"
                           "> Failed to find target with hash string 'android-34' in: /local/sdk\n* Try:\n",
                           encoding="utf-8")
            reason = build.build_failure(log, 0)
            self.assertIn("media", reason)
            self.assertIn("platforms;android-34", reason)
            self.assertNotIn("timed out", reason)

    def test_only_the_two_material_constructor_names_change(self):
        self.assertEqual(build._material_theme_data(SOURCE), UPDATED)
        self.assertEqual(build._material_theme_data(UPDATED), UPDATED)
        qualified = b"""import "package:flutter/material.dart" as m;
final t = m.ThemeData(
  cardTheme: const m.CardTheme(),
  dialogTheme: m.DialogTheme(),
);
"""
        self.assertEqual(build._material_theme_data(qualified), qualified.replace(
            b"m.CardTheme(", b"m.CardThemeData(").replace(b"m.DialogTheme(", b"m.DialogThemeData("))

    def test_comments_literals_other_widgets_and_unproven_types_are_untouched(self):
        other = (MATERIAL + '''// ThemeData(cardTheme: CardTheme())
/* ThemeData(dialogTheme: DialogTheme()) */
const docs = "ThemeData(cardTheme: CardTheme())";
const raw = r"""ThemeData(dialogTheme: DialogTheme())""";
const widget = CardTheme(child: SizedBox());
final t = ThemeData(
  cardTheme: CardTheme.of(context),
  dialogTheme: DialogTheme().data,
  extensions: [Other(cardTheme: CardTheme())],
);
final w = OtherThemeData(dialogTheme: DialogTheme());
final x = remote.ThemeData(cardTheme: CardTheme());
final y = ThemeData(dialogTheme: other.DialogTheme());
final z = ThemeData(cardTheme: CardTheme(child: SomeView()));
''').encode()
        nested = MATERIAL.encode() + b"/* outer /* inner */ ThemeData(cardTheme: CardTheme()) */"
        for source in (other, nested, SOURCE.replace(b"flutter/material", b"other/material"),
                       SOURCE + b"class CardTheme {}", SOURCE + b"class ThemeData {}"):
            self.assertEqual(build._material_theme_data(source), source)

    def test_real_isolation_journal_on_success_and_failed_compile(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            for version, expected, fail in (("3.29.3", SOURCE, False), ("3.44.8", UPDATED, False),
                                            ("3.44.8", UPDATED, True)):
                with self.subTest(version=version, fail=fail):
                    root = base / (version + str(fail))
                    executable = root / "sdk/bin/flutter"
                    save(executable.parent / "cache/flutter.version.json", {"frameworkVersion": version})
                    checkout = root / "checkout"
                    (checkout / PATH).parent.mkdir(parents=True)
                    (checkout / PATH).write_bytes(SOURCE)
                    config = dict(mode="source", root=str(checkout), source=str(checkout),
                                  name="Demo", commit="a"*40, flutter_version=version)
                    workspaces = []

                    def snapshot(config, workspace, layout):
                        workspaces.append(workspace)
                        (workspace / PATH).parent.mkdir(parents=True)
                        (workspace / PATH).write_bytes((checkout / PATH).read_bytes())

                    def invoke(args, **kwargs):
                        ws = kwargs["cwd"]
                        self.assertIn("--debug", args)
                        self.assertEqual((ws / PATH).read_bytes(), expected)
                        self.assertEqual((checkout / PATH).read_bytes(), SOURCE)
                        record = read(root / "recovery" / (ws.name + ".json"))
                        edits = record["replacements"]
                        if version == "3.44.8":
                            self.assertTrue(edits[0]["material_theme_data"])
                            self.assertEqual(base64.b64decode(edits[0]["original"]), SOURCE)
                        else:
                            self.assertFalse(edits)
                        if fail:
                            return Mock(returncode=1)
                        apk = ws / "build/app/outputs/flutter-apk/app-debug.apk"
                        apk.parent.mkdir(parents=True)
                        apk.write_bytes(b"debug")
                        return Mock(returncode=0)

                    with patch.object(build, "DATA", root), patch.object(build, "flutter_path", return_value=executable), \
                         patch.object(build, "snapshot_layout", return_value=(".", ())), \
                         patch.object(build, "snapshot", side_effect=snapshot), \
                         patch.object(build, "local_pub_environment", return_value={}), \
                         patch.object(build, "source_patch", return_value=None), \
                         patch.object(build, "capture_source_patch", return_value=None), \
                         patch.object(build.build_network, "configure", return_value="offline"), \
                         patch.object(build.page_size, "verify", return_value={}), \
                         patch.object(build, "identify", return_value={"package": "example.ui", "debug": True}), \
                         patch.object(build.subprocess, "run", side_effect=invoke):
                        if fail:
                            with self.assertRaisesRegex(ValueError, "Flutter 构建失败"):
                                build.produce(config, root/"bundle", lambda _: None)
                        else:
                            result = build.produce(config, root/"bundle", lambda _: None)
                            self.assertEqual(result["build_compatibility"], build.FLUTTER_BUILD_COMPATIBILITY)
                    self.assertEqual((workspaces[0] / PATH).read_bytes(), SOURCE)
                    self.assertEqual((checkout / PATH).read_bytes(), SOURCE)
                    self.assertFalse(list((root / "recovery").glob("*.json")))

    def test_crash_recovery_preserves_external_edits_then_restores_exact_source(self):
        with TemporaryDirectory() as tmp, patch.object(build, "DATA", Path(tmp)):
            root = Path(tmp)
            target = root / "workspaces/run/app" / PATH
            target.parent.mkdir(parents=True)
            target.write_bytes(b"external edit")
            journal = root / "recovery/run.json"
            save(journal, dict(workspace="run", project_relative="app", files={}, replacements=[
                dict(path=PATH, original=base64.b64encode(SOURCE).decode(),
                     updated=hashlib.sha256(UPDATED).hexdigest(), material_theme_data=True)
            ]))
            with self.assertRaisesRegex(ValueError, "隔离区源码已被修改"):
                build.restore(journal)
            self.assertTrue(journal.exists())
            self.assertEqual(target.read_bytes(), b"external edit")
            target.write_bytes(UPDATED)
            build.restore(journal)
            self.assertFalse(journal.exists())
            self.assertEqual(target.read_bytes(), SOURCE)
