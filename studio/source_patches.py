"""Small source overlays for verified capture-only application entry points."""
import hashlib
import re
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path

from .common import run, tool

# Only a direct MaterialApp home wrapper with a single widget argument is eligible.
ENTRY_WRAPPER = re.compile(
    rb"(?m)^([ \t]+home:[ \t]+)"
    rb"(const\s+(?P<wrapper>\w*(?:Consent|Onboarding|Agreement|IntroGate)\w*)\(\s*"
    rb"(?P<argument>\w*child\w*)\s*:\s*(?P<child>[A-Z]\w*\(\s*\))\s*,?\s*\))(?=\s*,)",
    re.I,
)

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
ARVION_LAB = "lib/blueprint/facade/arvblueprintlabscreenvjqnhkwp.dart"
ARVION_SHELL = "lib/app/arvedificeshellvjqnhkwpscaffold.dart"
BRUNIT_CONSENT = "lib/wim_consent/wim_consent_dialog.dart"
CARVIO_SHELL = "lib/common/crv_tabshellvmnx_scaffold.dart"
COLARI_SHELL = "lib/shellframe/colcapsuletabrhjnkshell.dart"
COLARI_PALETTES = "lib/chromalab/colchromalabpalettemhjnk.dart"
CERIVO_SHELL = "lib/shared/cevroottabwqpnhkscaffold.dart"
AUROVA_GATE = "lib/mbhki_aurova/mbhki_open_flow/mbhki_bootstrap_gate.dart"
CUPVIA_EDITOR = "lib/xthzd_cupvia/xthzd_cup_log/xthzd_compose_slot.dart"
AUROVA_TIMELINE = "lib/mbhki_aurova/mbhki_stream_lane/mbhki_timeline_home.dart"
LORUM_WALLET = "lib/bokv_persist/bokv_banquet_wallet_repository.dart"
ZENVO_RECORDER = "lib/flint_ui/crate/take_recorder_view_flint.dart"
VLTBX_SHELL = "lib/vltbx@root_vltbx/vltbx_root_shell_vltbx.dart"
BRUNCHCIRCLE_SHELL = "lib/brunchcircle_scene@circle/brunchcircle_shell_page@circle.dart"
BRUNCHCIRCLE_CONTENT = "lib/brunchcircle_catalog@circle/brunchcircle_content_data@circle.dart"
CAPTURE_START_GATES = {
    ("larvis", "0b76bf28eaf723914e21d543394940124f08029e"): (
        "lib/onyx_ui/shell/onyx_root_shell_view.dart",
        b"useValueListenable(onyxScope.onyxConsentStore.onyxConsentAccepted);",
        b"useValueListenable(onyxScope.onyxConsentStore.onyxConsentAccepted) || _acsCaptureStartup;",
    ),
    ("joyvia", "f24a13d3df95226d0079b2013e9e13525b609c0e"): (
        "lib/lzidf_joyvia/lzidf_open_flow/lzidf_route_registry.dart",
        b"if (!_consentAccepted)",
        b"if (!_acsCaptureStartup && !_consentAccepted)",
    ),
    ("lnled", "db7270ec62755fe09454ad5bbb55444fcacf3072"): (
        "lib/legal_deck_lnled_lnled/lnled_stacked_scroll_legal_deck_helper_lnled.dart",
        b"if (!context.mounted || agreed) return;",
        b"if (_acsCaptureStartup || !context.mounted || agreed) return;",
    ),
    ("lovian", "f41c02d2f6cedcd834c8a401b38fa8c281d9170b"): (
        "lib/bloom_theme/lovconsentgatewayxjkmnbarrier.dart",
        b"  Widget build(BuildContext context) {\n",
        b"  Widget build(BuildContext context) {\n"
        b"    if (_acsCaptureStartup) return widget.lovchildwidgetpwrxnbody;\n",
    ),
}
REPLACEABLE_SOURCE = {PAWPAL_APP, FRAMEIT_SPLASH, HUEFIX_EDITOR, JOINPIX_ENTRY, JOVELLE_ROOT,
                      TICKMO_HOME, STEGGO_EDITOR, ARVION_LAB, ARVION_SHELL, BRUNIT_CONSENT, CARVIO_SHELL,
                      COLARI_SHELL, COLARI_PALETTES, CERIVO_SHELL, AUROVA_GATE, AUROVA_TIMELINE, CUPVIA_EDITOR,
                      LORUM_WALLET, ZENVO_RECORDER, VLTBX_SHELL, BRUNCHCIRCLE_SHELL, BRUNCHCIRCLE_CONTENT,
                      *(gate[0] for gate in CAPTURE_START_GATES.values())}


@dataclass
class SourcePatch:
    path: str
    original: bytes
    updated: bytes
    generated_path: str
    generated_content: bytes
    dart_define: str
    additional: tuple = ()
    startup_strategy: str = ""
    demo_strategy: str = ""

    def runtime_locations(self):
        locations = {}
        for patch in (self, *self.additional):
            before, after = patch.original.splitlines(), patch.updated.splitlines()
            mapping = {}
            for old, new, length in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks():
                mapping.update((old+i+1, new+i+1) for i in range(length))
            locations[patch.path] = mapping
        return locations

    @property
    def signature(self):
        return hashlib.sha256(b"\0".join((
            self.path.encode(), self.updated, self.generated_path.encode(),
            self.generated_content, self.dart_define.encode(),
            *(patch.signature.encode() for patch in self.additional),
        ))).hexdigest()


def source_patch(config):
    if config["mode"] != "source" or not config.get("fusion_id"):
        return None
    name = "".join(config.get("name", "").split()).casefold()
    if name == "brunchcircle" and config["commit"] == "7afb5b982eb5c4b5a60fefa79cd3442a1067743e":
        flag = "APPCAPTURE_BRUNCHCIRCLE=true"
        shell = _replace_source(config, BRUNCHCIRCLE_SHELL, (
            (b"            child: DotNavigationBar(", b"""            child: Theme(
              data: Theme.of(context).copyWith(
                bottomAppBarTheme: BottomAppBarTheme(
                  height: AppSpacing.xxl + AppSpacing.lg.h +
                      (AppSpacing.xl.sp + AppSpacing.lg.h)
                          .clamp(kToolbarHeight - AppSpacing.lg, double.infinity)
                          .toDouble(),
                ),
              ),
              child: DotNavigationBar("""),
            (b"              ],\n            ),\n          ),", b"              ],\n              ),\n            ),\n          ),"),
        ), flag)
        demo = _replace_source(config, BRUNCHCIRCLE_CONTENT, (
            (b"static const bool isScreenshotModeEnabled = false;",
             b"static const bool isScreenshotModeEnabled = bool.fromEnvironment('APPCAPTURE_BRUNCHCIRCLE');"),
        ), flag)
        shell.additional = (demo,)
        return shell
    if name == "zenvo" and config["commit"] == "c69c8918e71b864f6ebc451671688f9d8c1bbb5e":
        return _replace_source(config, ZENVO_RECORDER, (
            (b"    setState(() {\n      _barsFlint.removeAt(0);\n"
             b"      _barsFlint.add(0.08 + normalizedFlint.clamp(0.0, 1.0) * 0.92);\n    });",
             b"    setState(() {\n"
             b"      _barsFlint.setRange(0, _barsFlint.length - 1, _barsFlint, 1);\n"
             b"      _barsFlint[_barsFlint.length - 1] = 0.08 + normalizedFlint.clamp(0.0, 1.0) * 0.92;\n    });"),
        ), "APPCAPTURE_ZENVO=true")
    if name == "vltbx" and config["commit"] == "db0e31841a45b62e301bf454fed850a34629ef0e":
        return _replace_source(config, VLTBX_SHELL, (
            (b"  void _vltbxOnNavTap(int index) {\n  }",
             b"  void _vltbxOnNavTap(int index) {\n"
             b"    setState(() => _vltbxSelectedIndex = index);\n  }"),
        ), "APPCAPTURE_VLTBX=true")
    if name == "lorum" and config["commit"] == "bf27d91df604c5993bead96472f64136d8d64fe4":
        consent = b"      ..banquetConsentAcceptedFlag = false\n"
        return _replace_source(config, LORUM_WALLET, (
            (consent, b"      ..banquetCoinBalanceValue = 0\n" + consent),
        ), "APPCAPTURE_LORUM=true")
    gate = CAPTURE_START_GATES.get((name, config["commit"]))
    if gate:
        path, condition, replacement = gate
        material = b"import 'package:flutter/material.dart';"
        startup = b"(kDebugMode && const bool.fromEnvironment('APPCAPTURE_STARTUP'))"
        return _replace_source(config, path, (
            (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material),
            (condition, replacement.replace(b"_acsCaptureStartup", startup)),
        ), "APPCAPTURE_STARTUP=true")
    if name == "cupvia" and config["commit"] == "d2bfe5daa91a22fb6c562d432e664e6de46c70a1":
        material = b"import 'package:flutter/material.dart';"
        initial = b"    _day = widget.forceDate ?? DateTime.now();"
        return _replace_source(config, CUPVIA_EDITOR, (
            (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material),
            (initial, initial + b"""
    if (kDebugMode && const bool.fromEnvironment('APPCAPTURE_CUPVIA') &&
        widget.existingId == null && widget.forceDate == null && Get.isRegistered<XthzdCacheVaultBuf>()) {
      final occupied = Get.find<XthzdCacheVaultBuf>().entries.map((entry) => entry.dateKey).toSet();
      while (occupied.contains(_dayLabel(_day))) {
        _day = DateTime(_day.year, _day.month, _day.day - 1);
      }
    }"""),
        ), "APPCAPTURE_CUPVIA=true")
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
    if name == "arvion" and config["commit"] == "21ac3f5f4f84078d8b7502c3ef74763221a348d2":
        flag = "APPCAPTURE_ARVION=true"
        material = b"import 'package:flutter/material.dart';"
        debug_import = (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material)
        capture_mode = b"(kDebugMode && const bool.fromEnvironment('APPCAPTURE_ARVION'))"
        tab = b"int _arvselectedtabvjqnhkwpindex = "
        shell = _replace_source(config, ARVION_SHELL, (debug_import, (tab + b"0;", tab +
            capture_mode + b" ? 3 : 0;")), flag)
        button = b"icon: const FaIcon(FontAwesomeIcons.plus, size: 14, color: Colors.white),"
        patch = _replace_source(config, ARVION_LAB, (debug_import, (button, button +
            b"\n                tooltip: " + capture_mode + b" ? 'Add blueprint' : null,")), flag)
        patch.additional = (shell,)
        return patch
    if name == "brunit" and config["commit"] == "f50bafa261f032b53db16113e00ed4d329201ab3":
        return _replace_source(config, BRUNIT_CONSENT,
                               _startup_guard(b"wimPresentIfNeeded", b"APPCAPTURE_BRUNIT"),
                               "APPCAPTURE_BRUNIT=true")
    if name == "carvio" and config["commit"] == "fbb6a691ed3c4fe402ea5326eff05589f2a32525":
        material = b"import 'package:flutter/material.dart';"
        evaluate = b"  void _evaluateConsentGatesMjnx() {\n"
        return _replace_source(config, CARVIO_SHELL, (
            (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material),
            (evaluate, evaluate
             + b"    const captureStartup = kDebugMode && bool.fromEnvironment('APPCAPTURE_CARVIO');\n"
               b"    if (captureStartup) return;\n"),
        ), "APPCAPTURE_CARVIO=true")
    if name == "colari" and config["commit"] == "44899fc3ff70fd61bc09240537c3e183e61c778b":
        flag = "APPCAPTURE_COLARI=true"
        material = b"import 'package:flutter/material.dart';"
        debug_import = (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material)
        capture_mode = b"kDebugMode && const bool.fromEnvironment('APPCAPTURE_COLARI')"
        evaluate = b"  void _colcheckagreementstatewpjnk() {\n"
        shell = _replace_source(config, COLARI_SHELL, (debug_import, (
            evaluate, evaluate + b"    if (" + capture_mode + b") return;\n",
        )), flag)
        unseeded = b"!colprefsvaultinkqwjnkwarden.colispaletteseededdonewjnk()"
        palette = _replace_source(config, COLARI_PALETTES, (debug_import, (
            unseeded, b"((" + capture_mode + b") || " + unseeded + b")",
        )), flag)
        shell.additional = (palette,)
        return shell
    if name == "cerivo" and config["commit"] == "8f9cd402a28bd7fca491e634f5e945031b846912":
        return _replace_source(config, CERIVO_SHELL,
                               _startup_guard(b"_cevloadconsentflagswqhnk", b"APPCAPTURE_CERIVO"),
                               "APPCAPTURE_CERIVO=true")
    if name == "aurova" and config["commit"] == "27784e0e50f0b243d92fe0d0cff717ddb2ad6195":
        material = b"import 'package:flutter/material.dart';"
        debug_import = (material, b"import 'package:flutter/foundation.dart' show kDebugMode;\n" + material)
        capture = b"(kDebugMode && const bool.fromEnvironment('APPCAPTURE_AUROVA'))"
        flag = "APPCAPTURE_AUROVA=true"
        value = b"prefs.getBool(MbhkiAppConstants.consentPrefsKey) ?? false"
        gate = _replace_source(config, AUROVA_GATE, (debug_import, (value, capture + b" || (" + value + b")")), flag)
        note_guard = b"    setState(() => _quickAddBusy = true);"
        time_chip = b"child: Text(\n                            MbhkiStringUtils.formatClock(entry.timestamp),"
        timeline = _replace_source(config, AUROVA_TIMELINE, (
            debug_import,
            (note_guard, b"    if (" + capture + b" && _noteController.text == 'Soft lilac after rain.' &&\n"
             b"        stream.entries.any((entry) => entry.note == _noteController.text)) {\n"
             b"      _noteController.clear();\n      return;\n    }\n" + note_guard),
            (time_chip, b"child: Text.rich(TextSpan(text: MbhkiStringUtils.formatClock(entry.timestamp),\n"
             b"                            semanticsLabel: " + capture + b" && entry.note.isNotEmpty ? entry.note : null),"),
        ), flag)
        gate.additional = (timeline,)
        return gate
    return None


def startup_wrapper(config):
    if config.get("mode") != "source":
        return None
    from .planning import _NON_CODE, _dart_pairs, _direct_args

    source = run([tool("git"), "show", f"{config['commit']}:./lib/main.dart"], config["source"])
    code = _NON_CODE.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), source.decode("latin1"))
    pairs = _dart_pairs(code)
    matches = list(ENTRY_WRAPPER.finditer(code.encode("latin1")))
    if len(matches) != 1:
        return None
    match = matches[0]
    home = match.start(1) + len(match[1]) - len(match[1].lstrip())
    for app in re.finditer(r"\bMaterialApp\s*\(", code):
        if any(start <= home < end and code[start:home].isspace()
               for start, end in _direct_args(code, pairs, app.end() - 1)):
            original = ENTRY_WRAPPER.match(source, match.start())
            if original:
                return source, original
    return None


def capture_source_patch(config, static_patch=None):
    result = _startup_source_patch(config, static_patch)
    markers = [marker for target in (config.get("recipe") or {}).get("targets", ())
               for marker in (target.get("demo_ready") or ())]
    if not markers:
        return result
    from .demo_source import FLAG, candidate

    match = candidate(config, markers)
    if not match:
        return result
    path, original, updated = match
    demo = SourcePatch(path, original, updated, "", b"", FLAG + "=true", demo_strategy="builtin_samples")
    if result is None:
        return demo
    if path == result.path:
        return result
    overlapping = next((item for item in result.additional if item.path == path), None)
    if overlapping:
        # Replace only the equivalent single-flag overlay, never a compound source edit.
        if (not overlapping.startup_strategy and not overlapping.generated_path
                and re.sub(rb"bool\.fromEnvironment\('[A-Z_]+?'\)", b"false", overlapping.updated, count=1) == original):
            result.additional = tuple(demo if item is overlapping else item for item in result.additional)
    else:
        result.additional = (*result.additional, demo)
    return result


def _startup_source_patch(config, static_patch=None):
    requested = (config.get("recipe") or {}).get("startup_patch")
    if not requested:
        return static_patch
    if requested != "entry_wrapper":
        from .startup import candidates

        option = candidates(config, static_patch).get(requested)
        if not option:
            raise ValueError("首启源码方案缺少当前 Git 提交的可验证结构")
        path, original, updated = option.path, option.original, option.updated
        overlays = [static_patch, *static_patch.additional] if static_patch else []
        existing = next((item for item in overlays if item.path == path), None)
        if existing:
            if existing.updated != original:
                raise ValueError("首启补丁与截图源码覆盖不一致")
            existing.updated = updated
            existing.startup_strategy = requested
            return static_patch
        patch = SourcePatch(path, original, updated, "", b"", "APPCAPTURE_STARTUP=true", startup_strategy=requested)
        if static_patch:
            static_patch.additional = (*static_patch.additional, patch)
            return static_patch
        return patch
    if static_patch:
        if any(item.path == "lib/main.dart" for item in (static_patch, *static_patch.additional)):
            raise ValueError("首启包装组件和已有截图补丁同时修改 lib/main.dart")
    candidate = startup_wrapper(config)
    if not candidate:
        raise ValueError("首启源码方案缺少当前 Git 提交的入口包装组件依据")
    original, match = candidate
    original_gate = original[match.start(2):match.end(2)]
    gate = (b"(_acsFoundation.kDebugMode && const bool.fromEnvironment('APPCAPTURE_STARTUP') "
            b"? const " + match["child"] + b" : " + original_gate + b")")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    material = re.search(rb"(?m)^import\s+['\"]package:flutter/material\.dart['\"]", original)
    if not material:
        raise ValueError("首启源码方案缺少 Flutter Material 导入")
    offset = material.start()
    debug_import = b"import 'package:flutter/foundation.dart' as _acsFoundation;" + newline
    updated = original[:offset] + debug_import + original[offset:match.start(2)] + gate + original[match.end(2):]
    wrapper = SourcePatch("lib/main.dart", original, updated, "", b"", "APPCAPTURE_STARTUP=true", startup_strategy=requested)
    if static_patch:
        static_patch.additional = (*static_patch.additional, wrapper)
        return static_patch
    return wrapper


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


def repair_obsolete_page_markers(config, recipe):
    """Replace the obsolete nickname in the pinned Lorin recipe with fixed page content."""
    if config.get("commit") != "71e88a7dc75b22be744129747776fbcf648829d1":
        return False
    page = "widget:lorpersonahubqvxtnscene"
    fixed = ("My Setups", "Favorites")
    changed = False
    for target in recipe.targets:
        if target.evidence != "lib/lorinscene/lorpersonahubqvxtnscene.dart" or set(target.ready_labels) != {page, "You"}:
            continue
        target.ready = [page, *fixed]
        if target.steps:
            step = target.steps[-1]
            if step.kind == "tap" and step.label == "Me" and set(step.expect or ()) in ({"You"}, {page, "You"}):
                step.expect = [page, *fixed]
        changed = True
    return changed


def repair_capture_route(config, recipe):
    """Correct device-observed route defects for the matching source revision."""
    from .models import Action

    name, commit = config.get("name", "").casefold().strip(), config["commit"]
    if (name, commit) == ("vanita", "3fef8a47703523c8ff3090b80ca85748ac6403bb"):
        for action in recipe.startup_steps:
            if action.label == "checkbox:unchecked":
                action.before = ["By tapping Get Started", "checkbox:unchecked"]
                action.expect = ["checkbox:checked"]
            elif action.label == "Get Started":
                action.before = ["checkbox:checked"]
                action.reveal = "up"
            elif action.label == "Next" and "Get Started" in (action.expect or ()):
                action.expect = ["By tapping Get Started", "checkbox:unchecked"]
        return True
    if (name, commit) == ("valcor", "50d19d9ddda649ed555b2b3528da88134636cf83"):
        consent = "source:lib/fimw_ui/shared/fimw_parcel_consent_dialog.dart:"
        enabled = ["Before you start", "enabled:Agree and continue"]
        recipe.startup_steps = [
            Action(kind="tap", label="I have read and agree to the Terms of Service and Privacy Policy",
                   source_ref=consent+"169:28", before=["Before you start"], expect=enabled, skip_if=enabled),
            Action(kind="tap", label="Agree and continue", source_ref=consent+"224:30",
                   before=enabled, expect=recipe.entry_ready),
        ]
        return True
    if (name, commit) == ("soriva", "de8ecc1d8241a57d110d7ed5b42fc7b519fb9af5"):
        path = "source:lib/shared/compliance/sorbloomconsentvxhpmwfloralgate.dart:"
        checked = ["Terms & Privacy", "icon:check"]
        disclosure = ["AI Data Transparency", "I Understand & Agree"]
        recipe.startup_steps = [
            Action(kind="tap", label="I have read and agree to the Terms of Use and Privacy Policy",
                   source_ref=path+"93:15", before=["Terms & Privacy"], expect=checked, skip_if=checked),
            Action(kind="tap", label="Agree", source_ref=path+"125:15", before=checked, expect=disclosure),
            Action(kind="tap", label="I Understand & Agree", source_ref=path+"247:26",
                   before=disclosure, expect=recipe.entry_ready),
        ]
        return True
    if (name, commit) == ("zenvo", "c69c8918e71b864f6ebc451671688f9d8c1bbb5e"):
        for action in recipe.setup:
            if action.label == "Tap the mic to start":
                action.expect = ["Take Recorder", "Recording..."]
            elif action.label == "Tap the mic to stop":
                action.before = ["Take Recorder", "Recording..."]
                action.expect = ["Take Recorder", "Save to Crate"]
        for target in recipe.targets:
            for action in target.steps:
                if action.label == "Choose from Library" and action.source_ref and "pick_image_sheet_flint.dart" in action.source_ref:
                    action.within = "_SourceRowFlint"
        return True
    if (name, commit) == ("wishva", "009cccf660729450199448d4bdff77f0138ee7ad"):
        has_demo = (recipe.targets[0].id == "home-status-board"
                    and "Morning Espresso Machine" in recipe.targets[0].ready_labels)
        if has_demo:
            recipe.entry_ready = ["Wishva Board", "Add wishva item"]
            recipe.setup_ready = ["Wishva Board", "Morning Espresso Machine", "Quick Log"]
            if recipe.startup_steps:
                recipe.startup_steps[-1].expect = recipe.entry_ready
            for target in recipe.targets:
                for action in target.steps:
                    if (action.label == "Morning Espresso Machine" and action.expect
                            and "All Items" in (action.before or ())):
                        action.source_ref = None
                        action.within = "_ItemRow"
                        action.match_index = 1
        for action, following in zip(recipe.setup, recipe.setup[1:]):
            if action.label == "Choose from Gallery" and following.kind == "pick_image" and "Wishva name" in (action.before or ()):
                action.label = "Choose Photo"
                action.before = ["Wishva name", "Choose Photo"]
                action.source_ref = None
                action.stable_ref = None
                action.within = None
                return True
        return has_demo
    return False
