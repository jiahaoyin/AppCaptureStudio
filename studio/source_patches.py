"""Small source overlays for verified capture-only application entry points."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

from .common import run, tool

PAWPAL_APP = "lib/app/paw_pal_app.dart"
PAWPAL_DEMO = "lib/app/appcapture_studio_pawpal_demo.dart"
PAWPAL_DEFINE = "APPCAPTURE_PAWPAL=true"
FRAMEIT_SPLASH = "lib/fra1234ye/frashou1234ye.dart"
FRAMEIT_DEFINE = "APPCAPTURE_FRAMEIT=true"
HUEFIX_EDITOR = "lib/views/Hubian312jiHueFix.dart"
HUEFIX_DEFINE = "APPCAPTURE_HUEFIX=true"
JOINPIX_ENTRY = "lib/main.dart"
JOINPIX_DEFINE = "APPCAPTURE_JOINPIX=true"
JOVELLE_ROOT = "lib/jovglimmerelunroot/jovpanelrootlune.dart"
JOVELLE_DEFINE = "APPCAPTURE_JOVELLE=true"
TICKMO_HOME = "lib/page@collection@tickmo/list_page_tickmo.dart"
TICKMO_OLD_HOME_COMMIT = "e8036e63db3ee1fdd82f5a0c285199b7ea6ad9ac"
STEGGO_EDITOR = "lib/pages/ste2345go_neirong_shuru_ye.dart"
STEGGO_CAPTURE_COMMIT = "a500c0b645e2b4f826b92a58288f5872b4baed0b"
REPLACEABLE_SOURCE = {PAWPAL_APP, FRAMEIT_SPLASH, HUEFIX_EDITOR, JOINPIX_ENTRY, JOVELLE_ROOT,
                      TICKMO_HOME, STEGGO_EDITOR}


@dataclass
class SourcePatch:
    path: str
    original: bytes
    updated: bytes
    generated_path: str
    generated_content: bytes
    dart_define: str

    @property
    def signature(self):
        return hashlib.sha256(b"\0".join((
            self.path.encode(), self.updated, self.generated_path.encode(),
            self.generated_content, self.dart_define.encode(),
        ))).hexdigest()


def source_patch(config):
    if config["mode"] != "source" or not config.get("fusion_id"):
        return None
    name = "".join(config.get("name", "").split()).casefold()
    if name == "pawpal":
        demo = Path(__file__).with_name("pawpal_capture_demo.dart").read_bytes()
        return _replace_source(config, PAWPAL_APP, PAWPAL_EDITS, PAWPAL_DEFINE, PAWPAL_DEMO, demo)
    if name == "frameit":
        return _replace_source(config, FRAMEIT_SPLASH, FRAMEIT_EDITS, FRAMEIT_DEFINE)
    if name == "huefix":
        return _replace_source(config, HUEFIX_EDITOR, HUEFIX_EDITS, HUEFIX_DEFINE)
    if name == "joinpix":
        return _replace_source(config, JOINPIX_ENTRY, JOINPIX_EDITS, JOINPIX_DEFINE)
    if name == "jovelle":
        return _replace_source(config, JOVELLE_ROOT, JOVELLE_EDITS, JOVELLE_DEFINE)
    if name == "tickmo":
        edits = _startup_guard(b"_checkAgreementTickmo", b"APPCAPTURE_TICKMO")
        if config["commit"] == TICKMO_OLD_HOME_COMMIT:
            edits += (TICKMO_EMPTY_HOME_EDIT,)
        return _replace_source(config, TICKMO_HOME, edits, "APPCAPTURE_TICKMO=true")
    if name == "steggo" and config["commit"] == STEGGO_CAPTURE_COMMIT:
        return _replace_source(config, STEGGO_EDITOR, STEGGO_EDITS, "APPCAPTURE_STEGGO=true")
    return None


PAWPAL_EDITS = (
    (
        b"import 'package:flutter/material.dart';",
        b"import 'package:flutter/foundation.dart';\n"
        b"import 'package:flutter/material.dart';\n"
        b"import 'appcapture_studio_pawpal_demo.dart';",
    ),
    (
        b"class PawPalApp extends StatelessWidget {",
        b"const _captureStartup = kDebugMode && bool.fromEnvironment('APPCAPTURE_PAWPAL');\n\n"
        b"class PawPalApp extends StatelessWidget {",
    ),
    (
        b"create: (BuildContext _) => CompanionKeeper()..awakenDen(),",
        b"create: (BuildContext _) => _captureStartup\n"
        b"          ? createCaptureCompanionKeeper()\n"
        b"          : (CompanionKeeper()..awakenDen()),",
    ),
    (
        b"final bool accepted = await PawAgreementPage.hasAccepted();",
        b"final bool accepted = _captureStartup || await PawAgreementPage.hasAccepted();",
    ),
)
FRAMEIT_EDITS = (
    (
        b"import 'package:flutter/material.dart';",
        b"import 'package:flutter/foundation.dart';\nimport 'package:flutter/material.dart';",
    ),
    (
        b"final hasAgreed = await AgreementPage.hasAgreedToTerms();",
        b"const captureStartup = kDebugMode && bool.fromEnvironment('APPCAPTURE_FRAMEIT');\n"
        b"    final hasAgreed = captureStartup || await AgreementPage.hasAgreedToTerms();",
    ),
)
HUEFIX_EDITS = (
    (
        b"import 'package:flutter/material.dart';",
        b"import 'package:flutter/foundation.dart';\nimport 'package:flutter/material.dart';",
    ),
    (
        b"child: const Icon(\n                Icons.add_photo_alternate_rounded,\n                size: 56,\n                color: Colors.white,\n              ),",
        b"child: Semantics(\n"
        b"                label: kDebugMode && const bool.fromEnvironment('APPCAPTURE_HUEFIX')\n"
        b"                    ? 'Open image import' : null,\n"
        b"                button: true,\n"
        b"                child: const Icon(Icons.add_photo_alternate_rounded, size: 56, color: Colors.white),\n"
        b"              ),",
    ),
    (
        b"Huan583xiaoHueFix(\n                hutubiao718HueFix: Icons.filter_vintage_rounded,\n"
        b"                hudioji529HueFix: _huxianshilvjing392HueFix,\n              ),",
        b"""Semantics(
                label: kDebugMode && const bool.fromEnvironment('APPCAPTURE_HUEFIX')
                    ? 'Open film filters' : null,
                button: true,
                child: Huan583xiaoHueFix(
                  hutubiao718HueFix: Icons.filter_vintage_rounded,
                  hudioji529HueFix: _huxianshilvjing392HueFix,
                ),
              ),""",
    ),
)
JOINPIX_EDITS = (
    (
        b"import 'package:flutter/material.dart';",
        b"import 'package:flutter/foundation.dart';\nimport 'package:flutter/material.dart';",
    ),
    (
        b"runApp(const Joying472yongzhuJoinPix());",
        b"const captureStartup = kDebugMode && bool.fromEnvironment('APPCAPTURE_JOINPIX');\n"
        b"  runApp(const Joying472yongzhuJoinPix(jpyi462xietongyiJoinPix: captureStartup));",
    ),
)
def _startup_guard(method, flag):
    signature = b"Future<void> " + method + b"() async {\n"
    return (
        (
            b"import 'package:flutter/material.dart';",
            b"import 'package:flutter/foundation.dart';\nimport 'package:flutter/material.dart';",
        ),
        (
            signature,
            signature + b"    const captureStartup = kDebugMode && bool.fromEnvironment('" + flag + b"');\n"
            b"    if (captureStartup) return;\n",
        ),
    )


JOVELLE_EDITS = _startup_guard(b"_jovcheckoverlaystatelune", b"APPCAPTURE_JOVELLE")

# The original batch predates Tickmo's f36679d empty-list height fix.
TICKMO_EMPTY_HOME_EDIT = (
    b"""? SingleChildScrollView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        child: SizedBox(
                          height: MediaQuery.of(context).size.height - 250,
                          child: const EmptyStateTickmo(),
                        ),
                      )""",
    b"""? LayoutBuilder(
                        builder: (contextTickmo, constraintsTickmo) {
                          final heightTickmo = constraintsTickmo.maxHeight;
                          return SingleChildScrollView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            child: SizedBox(
                              height: heightTickmo.isFinite && heightTickmo > 0 ? heightTickmo : 300.0,
                              child: const EmptyStateTickmo(),
                            ),
                          );
                        },
                      )""",
)

STEGGO_EDITS = (
    (
        b"import 'package:flutter/material.dart';",
        b"import 'package:flutter/foundation.dart';\nimport 'package:flutter/material.dart';",
    ),
    (
        b"      builder: (context, state) {\n        if (state is! TupianYixuanzeZhuangtai",
        b"      builder: (context, state) {\n"
        b"        const capture = kDebugMode && bool.fromEnvironment('APPCAPTURE_STEGGO');\n"
        b"        // The success listener is already replacing this route.\n"
        b"        if (capture && state is YinxieChenggongZhuangtai) return const SizedBox.shrink();\n"
        b"        if (state is! TupianYixuanzeZhuangtai",
    ),
)


def _replace_source(config, path, edits, dart_define, generated_path="", generated_content=b""):
    original = run([tool("git"), "show", f"{config['commit']}:./{path}"], config["source"])
    updated = original
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    for old, new in edits:
        old = old.replace(b"\n", newline)
        if updated.count(old) != 1:
            raise ValueError(f"应用入口源码已变化，无法定位截图专用替换点：{path}")
        updated = updated.replace(old, new.replace(b"\n", newline))
    return SourcePatch(path, original, updated, generated_path, generated_content, dart_define)
