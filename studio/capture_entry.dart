import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show AppLifecycleState;
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart' show HitTestResult;
import 'package:flutter/material.dart' show BottomNavigationBar, NavigationBar, NavigationDestination, MaterialApp, ButtonStyleButton, Checkbox, FloatingActionButton, IconButton, Icons, InkResponse, ListTile, TextField, Tooltip;
import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';
import 'main.dart' as application;
import 'appcapture_studio_adapter.dart' as adapter;
// ACS_IMPORT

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
  Icons.grid_view_rounded: 'grid_view_rounded',
  Icons.grid_view_outlined: 'grid_view_outlined',
  Icons.bookmark_border_rounded: 'bookmark_border_rounded',
  Icons.person_outline_rounded: 'person_outline_rounded',
  Icons.home_outlined: 'home_outlined',
  Icons.schedule_outlined: 'schedule_outlined',
  Icons.collections_bookmark_outlined: 'collections_bookmark_outlined',
  Icons.check: 'check',
};

Map<String, dynamic> _namedPages() {
  const data = String.fromEnvironment('ACS_NAMED_PAGES');
  if (data.isNotEmpty && data.length <= 2400) {
    try {
      final bytes = data.startsWith('z:')
          ? zlib.decode(base64Decode(data.substring(2))) : base64Decode(data);
      final decoded = jsonDecode(utf8.decode(bytes));
      if (decoded is Map<String, dynamic>) return decoded;
    } catch (_) {
      // A missing or incompatible route index leaves ordinary taps available.
    }
  }
  return {};
}

VoidCallback? _pageCallback(Widget widget) {
  if (widget is ButtonStyleButton) return widget.onPressed;
  if (widget is IconButton) return widget.onPressed;
  if (widget is FloatingActionButton) return widget.onPressed;
  if (widget is InkResponse) return widget.onTap;
  if (widget is GestureDetector) return widget.onTap;
  if (widget is ListTile && widget.enabled) return widget.onTap;
  return null;
}

VoidCallback? _disposeSession;

void disposeCapture() {
  _disposeSession?.call();
  _disposeSession = null;
}

// This entry is placed only in the isolated Debug build.
Future<void> main() async {
  if (!kDebugMode) throw StateError('Capture entry requires a debug build');
  final binding = WidgetsFlutterBinding.ensureInitialized();
  disposeCapture();
  final semantics = binding.ensureSemantics();
  Timer? poll;
  _disposeSession = () {
    poll?.cancel();
    semantics.dispose();
  };
  await adapter.prepareCapture();
  // ACS_INIT
  final cache = Directory.systemTemp.path;
  final request = File('$cache/acs_view.req');
  final result = File('$cache/acs_view.json');
  final editRequest = File('$cache/acs_edit.req');
  final editResult = File('$cache/acs_edit.json');
  final namedPages = _namedPages();
  int? lastView;
  poll = Timer.periodic(const Duration(milliseconds: 300), (_) {
    if (!request.existsSync() && !editRequest.existsSync()) return;
    try {
      final edit = editRequest.existsSync() ? jsonDecode(editRequest.readAsStringSync()) as Map : null;
      final requestedTab = edit?['tab'];
      final requestedPage = edit?['page'];
      final previousView = lastView;
      final viewStamp = DateTime.now().microsecondsSinceEpoch;
      lastView = viewStamp;
      // ACS_VIEW
      final bars = <Element>{};
      VoidCallback? selectTab;
      VoidCallback? openPage;
      var pageMatches = 0;

      // Only the last hit-tested view can authorize a single navigation command.
      // Resolve the current callback again instead of keeping a widget alive.
      Map<String, int> destination(Element bar, int index, int count, int selected,
          ValueChanged<int>? open, {bool disabled = false}) {
        bars.add(bar);
        final instance = identityHashCode(bar);
        if (open != null && !disabled && index != selected && count >= 2 && count <= 8 &&
            requestedTab is Map && previousView != null && requestedTab['view'] == previousView &&
            requestedTab['bar'] == bar.widget.runtimeType.toString() &&
            requestedTab['instance'] == instance && requestedTab['count'] == count &&
            requestedTab['index'] == index && requestedTab['selected'] == selected) {
          selectTab = () => open(index);
        }
        return {'index': index, 'count': count, 'selected': selected, 'instance': instance,
          if (disabled) 'disabled': 1,
          if (open != null && !disabled) 'view': viewStamp};
      }

      final editors = <EditableTextState>[];
      final labels = <Map<String, Object>>[];
      final focused = <Element>{};
      final editorContext = FocusManager.instance.primaryFocus?.context;
      if (editorContext is Element && editorContext.mounted) {
        focused.add(editorContext);
        editorContext.visitAncestorElements((ancestor) {
          focused.add(ancestor);
          return true;
        });
      }
      void visit(Element el) {
        final widget = el.widget;
        if (widget is Offstage && widget.offstage) return;
        final key = widget.key;
        final identifier = widget is Semantics ? widget.properties.identifier : null;
        final stable = <String>[
          if (key is ValueKey<String> && RegExp(r'^[A-Za-z0-9_.:/-]{1,100}$').hasMatch(key.value)) 'key:${key.value}',
          if (identifier != null && RegExp(r'^[A-Za-z0-9_.:/-]{1,100}$').hasMatch(identifier)) 'semantics:$identifier',
        ];
        String? label;
        if (widget is Text) label = widget.data ?? widget.textSpan?.toPlainText();
        if (widget is RichText) label = widget.text.toPlainText();
        if (widget is Semantics) label = widget.properties.label;
        if (widget is Tooltip) label = widget.message ?? widget.richMessage?.toPlainText();
        if (widget is TextField) label = widget.decoration?.labelText ?? widget.decoration?.hintText;
        if (widget is Checkbox && widget.onChanged != null) {
          label = widget.value == true ? 'checkbox:checked' : 'checkbox:unchecked';
        }
        if (widget is ButtonStyleButton && widget.onPressed != null && widget.child is Text) {
          final child = widget.child as Text;
          final text = child.data ?? child.textSpan?.toPlainText();
          if (text != null && text.trim().isNotEmpty) label = 'enabled:$text';
        }
        if (widget is ErrorWidget) {
          label = widget.message.isEmpty ? 'Flutter ErrorWidget' : widget.message;
        }
        if (widget is Icon && widget.icon != null) {
          final icon = widget.icon!;
          final name = captureIcons[icon];
          if (name != null) {
            label = 'icon:$name';
          } else if (icon.fontFamily == 'MaterialIcons' && icon.fontPackage == null) {
            label = 'icon:material_0x${icon.codePoint.toRadixString(16)}';
          }
        }
        String? source;
        if (widget is Icon || widget is Checkbox && widget.onChanged != null || widget is ListTile && widget.enabled && widget.onTap != null ||
            widget is TextField && !widget.obscureText || widget is FloatingActionButton && widget.onPressed != null ||
            widget is IconButton && widget.onPressed != null || widget is ButtonStyleButton && widget.onPressed != null ||
            widget is GestureDetector && (widget.onTap != null || widget.onTapUp != null) ||
            widget is InkResponse && widget.onTap != null) {
          final inspector = InspectorSerializationDelegate(service: WidgetInspectorService.instance);
          final location = inspector.additionalNodeProperties(el.toDiagnosticsNode())['creationLocation'];
          if (location is Map && location['file'] is String) {
            final uri = Uri.tryParse(location['file'] as String);
            final segments = uri?.pathSegments ?? const <String>[];
            final start = segments.lastIndexOf('lib');
            if (start >= 0 || uri?.scheme == 'package' && segments.length > 1) {
              final path = start >= 0 ? segments.skip(start).join('/') : 'lib/${segments.skip(1).join('/')}';
              source = 'source:$path:${location['line']}:${location['column']}';
            }
          }
        }
        if (source != null || stable.isNotEmpty || label != null && label.trim().isNotEmpty) {
          final box = el.findRenderObject();
          if (box is RenderBox && box.attached && box.hasSize) {
            final view = View.of(el);
            final screen = Offset.zero & (view.physicalSize / view.devicePixelRatio);
            final bounds = MatrixUtils.transformRect(box.getTransformTo(null), Offset.zero & box.size);
            final visible = bounds.intersect(screen);
            if (visible.isFinite && !visible.isEmpty) {
              for (final alignment in const [
                Alignment.center, Alignment(-.7, 0), Alignment(.7, 0),
                Alignment(0, -.7), Alignment(0, .7),
              ]) {
                final point = alignment.withinRect(visible);
                final hit = HitTestResult();
                binding.hitTestInView(hit, point, view.viewId);
                if (!hit.path.any((entry) => entry.target == box)) continue;
                final owners = <String>{widget.runtimeType.toString()};
                final instances = <String, int>{widget.runtimeType.toString(): identityHashCode(el)};
                // Resolve actual rendered destinations, including icon-only and
                // RTL bars. Never derive a tap by dividing the screen width.
                final chain = <Widget>{widget};
                Map<String, int>? tab;
                el.visitAncestorElements((ancestor) {
                  final bar = ancestor.widget;
                  if (tab == null && bar is NavigationBar) {
                    final matches = bar.destinations.asMap().entries.where((e) => chain.contains(e.value));
                    if (matches.length == 1) {
                      final item = matches.single.value;
                      tab = destination(ancestor, matches.single.key, bar.destinations.length, bar.selectedIndex,
                          item is NavigationDestination ? bar.onDestinationSelected : null,
                          disabled: bar.onDestinationSelected == null || item is NavigationDestination && !item.enabled);
                    }
                  }
                  if (tab == null && bar is BottomNavigationBar) {
                    final matches = bar.items.asMap().entries.where((e) =>
                        chain.contains(e.value.icon) || chain.contains(e.value.activeIcon));
                    if (matches.length == 1) {
                      tab = destination(ancestor, matches.single.key, bar.items.length, bar.currentIndex, bar.onTap,
                          disabled: bar.onTap == null);
                    }
                  }
                  chain.add(bar);
                  final type = ancestor.widget.runtimeType.toString();
                  owners.add(type);
                  instances.putIfAbsent(type, () => identityHashCode(ancestor));
                  return true;
                });
                final row = <String,Object>{'label': label ?? source ?? stable.first, 'x': (point.dx * view.devicePixelRatio).round(),
                  'y': (point.dy * view.devicePixelRatio).round(), 'editable': widget is TextField,
                  'owners': owners.toList(), 'instances': instances,
                  if (tab != null) 'tab': tab!,
                  if (widget is TextField && !widget.obscureText && widget.controller != null)
                    'inputFocus': focused.contains(el) || (widget.focusNode?.hasFocus ?? false),
                  if (widget is ErrorWidget) 'render_error': true};
                // Never push a route supplied by the host. A source-proven original
                // callback keeps the app's context, navigator and transition logic.
                final named = source == null ? null : namedPages[source];
                if (named is List && (named.length == 2 || named.length == 3 && named[2] == 'bound') &&
                    named[0] is String && named[1] is String) {
                  final open = _pageCallback(widget);
                  final app = el.findAncestorWidgetOfExactType<MaterialApp>();
                  final navigator = Navigator.maybeOf(el);
                  final bound = named.length == 3;
                  final allowed = const {'@push', '@go', '@get'}.contains(named[0]) ||
                      named[0] == '@generated' && app?.onGenerateRoute != null ||
                      app?.routes?.containsKey(named[0]) == true;
                  if (open != null && allowed &&
                      navigator != null && identical(navigator, Navigator.maybeOf(el, rootNavigator: true)) &&
                      ModalRoute.of(el)?.isCurrent == true) {
                    final instance = identityHashCode(el);
                    // Recycled list elements may now hold a different item. Bind
                    // parameterized navigation to the exact immutable widget too.
                    final control = identityHashCode(widget);
                    row['page'] = {'source': source, 'view': viewStamp, 'instance': instance, 'widget': named[1],
                      if (bound) 'control': control};
                    if (requestedPage is Map && requestedPage['source'] == source &&
                        (!bound || requestedPage['instance'] == instance && requestedPage['control'] == control)) {
                      pageMatches++;
                      if (requestedPage['widget'] == named[1] && requestedPage['instance'] == instance &&
                          previousView != null && requestedPage['view'] == previousView) {
                        openPage = open;
                      }
                    }
                  }
                }
                labels.add(row);
                // ACS_ROW
                for (final reference in stable) {
                  if (reference != row['label']) labels.add({...row, 'label': reference});
                }
                if (edit != null && requestedTab == null && requestedPage == null &&
                    widget is TextField && !widget.obscureText && !widget.readOnly &&
                    widget.enabled != false && (edit['selector'] == source || edit['selector'] == label || stable.contains(edit['selector'])) &&
                    (edit['within'] == null || owners.contains(edit['within']))) {
                  void findEditor(Element child) {
                    if (child is StatefulElement && child.state is EditableTextState) {
                      editors.add(child.state as EditableTextState);
                    } else {
                      child.visitChildren(findEditor);
                    }
                  }
                  el.visitChildren(findEditor);
                }
                if (source != null && label != null) labels.add({...row, 'label': source});
                if (widget is TextField && !widget.obscureText && widget.controller?.text.isNotEmpty == true) {
                  labels.add({...row, 'label': widget.controller!.text, 'editable': false, 'fieldValue': true});
                }
                if (widget is RichText) {
                  final painted = widget.text.toPlainText(includeSemanticsLabels: false);
                  if (painted.isNotEmpty && painted != label) {
                    labels.add({...row, 'label': painted});
                  }
                }
                break;
              }
            }
          }
        }
        el.visitChildren(visit);
      }
      final root = binding.rootElement;
      if (root != null) visit(root);
      if (edit != null) {
        final value = edit['value'];
        var applied = false;
        var uncertain = false;
        final now = DateTime.now().millisecondsSinceEpoch;
        final valid = edit['expires'] is int && now <= edit['expires'];
        final navigate = requestedTab != null && requestedPage == null && bars.length == 1
            ? selectTab : requestedTab == null && pageMatches == 1 ? openPage : null;
        // ACS_COMMAND
        if (requestedTab != null || requestedPage != null) {
          final age = previousView == null ? -1 : now - previousView ~/ 1000;
          if (valid && age >= 0 && age <= 3000 && navigate != null &&
              binding.lifecycleState == AppLifecycleState.resumed) {
            try {
              navigate();
              applied = true;
            } catch (_) {
              // A callback can change state before throwing. Never tap a second time.
              uncertain = true;
            }
          }
        } else if (valid && editors.length == 1 && value is String && value.length <= 120) {
          final editor = editors.single;
          if (editor.mounted && !editor.widget.readOnly && !editor.widget.obscureText) {
            editor.userUpdateTextEditingValue(TextEditingValue(text: value,
                selection: TextSelection.collapsed(offset: value.length)), SelectionChangedCause.keyboard);
            applied = editor.widget.controller.text == value;
          }
        }
        final tmp = File('${editResult.path}.tmp');
        tmp.writeAsStringSync(jsonEncode({'token': edit['token'], 'applied': applied,
          if (uncertain) 'uncertain': true}));
        tmp.renameSync(editResult.path);
      }
      final tmp = File('${result.path}.tmp');
      tmp.writeAsStringSync(jsonEncode(labels));
      tmp.renameSync(result.path);
    } finally {
      if (request.existsSync()) request.deleteSync();
      if (editRequest.existsSync()) editRequest.deleteSync();
    }
  });
  application.main();
}
