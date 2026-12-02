import 'dart:io';
import 'package:shared_preferences/shared_preferences.dart';

/// Populate the existing voice-note player with a local demonstration recording.
Future<void> prepareCapture() async {
  final sample = File('${Directory.systemTemp.parent.path}/files/appcapture_demo/outfit-note.wav');
  if (!await sample.exists()) return;
  final preferences = await SharedPreferences.getInstance();
  await preferences.setString('toolkit_voice_note_path', sample.path);
}
