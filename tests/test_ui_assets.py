from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from studio import server


class UIAssetsTest(TestCase):
    def test_entry_changes_only_the_url_for_the_asset_that_changed(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            markup = "\n".join(f'<link href="/{name}">' for name in server.UI_ASSETS)
            (directory / "index.html").write_text(markup, encoding="utf-8")
            for name in server.UI_ASSETS:
                (directory / name).write_text("original", encoding="utf-8")

            with patch.object(server, "UI_DIR", directory):
                first = server.ui_index()
                (directory / "style.css").write_text("updated", encoding="utf-8")
                second = server.ui_index()

            self.assertEqual(first.headers["Cache-Control"], "no-store")
            old = dict(zip(server.UI_ASSETS, first.body.splitlines()))
            new = dict(zip(server.UI_ASSETS, second.body.splitlines()))
            old_style, new_style = old.pop("style.css"), new.pop("style.css")
            self.assertIn(b"/style.css?v=", new_style)
            self.assertNotEqual(old_style, new_style)
            self.assertEqual(old, new)
