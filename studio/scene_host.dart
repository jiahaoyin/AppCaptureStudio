// Imported only by the temporary debug entry inside an isolated build.
import 'dart:io';
import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/material.dart';
import 'appcapture_studio_scenes.dart' as sceneFactory;
import 'appcapture_studio_storage.dart' as data;

class SceneHost {
  int _view = 0;
  final _anchors = <int, Element>{};
  final _routes = <String, Route<void>>{};
  String _storage = 'skipped';

  Future<void> prepare() async {
    if (!kDebugMode) return;
    // Only an installation created by this workstation has this private flag.
    final flag = File('${Directory.systemTemp.parent.path}/files/acs_scene_sandbox');
    try {
      if (!await flag.exists() || await flag.readAsString() != 'capture-v1') return;
      // A failed or interrupted bootstrap must never loop on the next launch.
      final lock = File('${Directory.systemTemp.path}/acs_scene_preparing');
      if (await lock.exists()) return;
      await lock.writeAsString(pid.toString(), flush: true);
      await data.prepareStorage();
      _storage = 'prepared';
      await lock.delete();
    } catch (_) {
      _storage = 'fallback';
      try {
        await File('${Directory.systemTemp.path}/acs_scene_preparing').writeAsString('skipped');
      } catch (_) {}
    }
  }

  void begin(int view) {
    _view = view;
    _anchors.clear();
  }

  // The caller has already checked visibility and hit-tested the point.
  void observe(Element element, Map<String, Object> row) {
    if (!kDebugMode || !element.mounted) return;
    final route = ModalRoute.of(element);
    if (route is! PageRoute || !route.isCurrent || !route.isActive) return;
    final navigator = Navigator.maybeOf(element);
    if (navigator == null || navigator != route.navigator) return;
    final key = identityHashCode(element);
    _anchors[key] = element;
    String? active;
    for (final entry in _routes.entries) {
      if (identical(entry.value, route)) active = entry.key;
    }
    row['host'] = {'view': _view, 'anchor': key, 'navigator': identityHashCode(navigator),
      'storage': _storage, if (active != null) 'ticket': active};
  }

  bool dispatch(Map request, int? previousView) {
    if (!kDebugMode) return false;
    final ticket = request['ticket'];
    if (ticket is! String || !RegExp(r'^[a-f0-9]{32}$').hasMatch(ticket)) return false;
    if (request['revert'] == true) {
      // Never invoke global back or pop an unrelated route after a lost reply.
      final page = _routes[ticket];
      if (page == null || !page.isCurrent || !page.isActive) return false;
      page.navigator!.removeRoute(page);
      _routes.remove(ticket);
      return true;
    }
    if (previousView == null || request['view'] != previousView || _routes.containsKey(ticket)) return false;
    final age = DateTime.now().microsecondsSinceEpoch - previousView;
    if (age < 0 || age > 3000000) return false;
    final anchor = _anchors[request['anchor']];
    final id = request['target'];
    if (anchor == null || !anchor.mounted || id is! String) return false;
    final route = ModalRoute.of(anchor);
    final navigator = Navigator.maybeOf(anchor);
    if (navigator == null || navigator != route?.navigator || route is! PageRoute ||
        !route.isCurrent || !route.isActive || navigator.userGestureInProgress ||
        request['navigator'] != identityHashCode(navigator)) return false;
    final child = sceneFactory.buildScene(id, anchor);
    if (child == null) return false;
    final themes = InheritedTheme.capture(from: anchor, to: navigator.context);
    final page = MaterialPageRoute<void>(builder: (_) => themes.wrap(child));
    _routes[ticket] = page;
    navigator.push<void>(page).whenComplete(() {
      if (identical(_routes[ticket], page)) _routes.remove(ticket);
    });
    return true;
  }
}
