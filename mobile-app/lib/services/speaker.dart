import 'package:flutter_tts/flutter_tts.dart';

class Speaker {
  Speaker._();
  static final instance = Speaker._();

  final FlutterTts _tts = FlutterTts();

  Future<void> speak(String text, {String lang = 'en-US', void Function()? onDone}) async {
    try {
      await _tts.stop();
      await _tts.setLanguage(lang);
      _tts.setCompletionHandler(() => onDone?.call());
      await _tts.speak(text);
    } catch (_) {}
  }

  Future<void> stop() async {
    try {
      await _tts.stop();
    } catch (_) {}
  }
}
