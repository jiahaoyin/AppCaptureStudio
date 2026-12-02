import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart' show HitTestResult;
import 'package:flutter/material.dart' show Icons, TextField, Tooltip;
import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';
import 'main.dart' as application;
import 'appcapture_studio_adapter.dart' as adapter;

final captureIcons = {
  Icons.add: 'add',
  Icons.add_rounded: 'add_rounded',
  Icons.add_photo_alternate: 'add_photo_alternate',
  Icons.add_photo_alternate_outlined: 'add_photo_alternate_outlined',
  Icons.add_photo_alternate_rounded: 'add_photo_alternate_rounded',
  Icons.photo_library: 'photo_library',
  Icons.photo_library_outlined: 'photo_library_outlined',
  Icons.filter_vintage_rounded: 'filter_vintage_rounded',
  Icons.camera_alt: 'camera_alt',
  Icons.camera_alt_outlined: 'camera_alt_outlined',
};

// This entry is placed only in the isolated Debug build.
Future<void> main() async {
  if (!kDebugMode) throw StateError('Capture entry requires a debug build');
  final binding = WidgetsFlutterBinding.ensureInitialized();
  binding.ensureSemantics();
  await adapter.prepareCapture();
  final cache = Directory.systemTemp.path;
  final request = File('$cache/acs_view.req');
  final result = File('$cache/acs_view.json');
  Timer.periodic(const Duration(milliseconds: 300), (_) {
    if (!request.existsSync()) return;
    try {
      final labels = <Map<String, Object>>[];
      void visit(Element el) {
        final widget = el.widget;
        if (widget is Offstage && widget.offstage) return;
        String? label;
        if (widget is Text) label = widget.data ?? widget.textSpan?.toPlainText();
        if (widget is RichText) label = widget.text.toPlainText();
        if (widget is Semantics) label = widget.properties.label;
        if (widget is Tooltip) label = widget.message ?? widget.richMessage?.toPlainText();
        if (widget is TextField) label = widget.decoration?.labelText ?? widget.decoration?.hintText;
        if (widget is ErrorWidget) {
          label = widget.message.isEmpty ? 'Flutter ErrorWidget' : widget.message;
        }
        if (widget is Icon && captureIcons.containsKey(widget.icon)) {
          label = 'icon:${captureIcons[widget.icon]}';
        }
        if (label != null && label.trim().isNotEmpty) {
          final box = el.findRenderObject();
          if (box is RenderBox && box.attached && box.hasSize) {
            final view = View.of(el);
            final center = box.localToGlobal(box.size.center(Offset.zero));
            final hit = HitTestResult();
            binding.hitTestInView(hit, center, view.viewId);
            if (center.isFinite && hit.path.any((entry) => entry.target == box)) {
              labels.add({'label': label, 'x': (center.dx * view.devicePixelRatio).round(),
                'y': (center.dy * view.devicePixelRatio).round(), 'editable': widget is TextField,
                if (widget is ErrorWidget) 'render_error': true});
            }
          }
        }
        el.visitChildren(visit);
      }
      final root = binding.rootElement;
      if (root != null) visit(root);
      final tmp = File('${result.path}.tmp');
      tmp.writeAsStringSync(jsonEncode(labels));
      tmp.renameSync(result.path);
    } finally {
      request.deleteSync();
    }
  });
  application.main();
}
