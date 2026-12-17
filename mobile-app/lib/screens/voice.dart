import 'dart:math';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:speech_to_text/speech_recognition_result.dart';
import 'package:speech_to_text/speech_to_text.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

class VoiceScreen extends StatefulWidget {
  const VoiceScreen({super.key, required this.context});
  final String context;
  @override
  State<VoiceScreen> createState() => _VoiceScreenState();
}

class _VoiceScreenState extends State<VoiceScreen> {
  final SpeechToText _stt = SpeechToText();
  String _words = '';
  bool _ready = false;
  bool _failed = false;
  bool _urdu = false;
  final List<double> _levels = [];
  double _lo = 0, _hi = 1;

  @override
  void initState() {
    super.initState();
    _urdu = context.read<AppState>().urdu;
    _start();
  }

  Future<void> _start() async {
    bool ok = false;
    try {
      ok = await _stt.initialize(onError: (_) {});
    } catch (_) {}
    if (!mounted) return;
    if (!ok) {
      setState(() => _failed = true);
      return;
    }
    setState(() => _ready = true);
    await _listen();
  }

  Future<void> _listen() async {
    _words = '';
    _levels.clear();
    await _stt.listen(
      onResult: (SpeechRecognitionResult r) {
        if (mounted) setState(() => _words = r.recognizedWords);
      },
      localeId: _urdu ? 'ur_PK' : 'en_US',
      onSoundLevelChange: (level) {
        _lo = min(_lo, level);
        _hi = max(_hi, level);
        final v = ((level - _lo) / (_hi - _lo + 0.001)).clamp(0.08, 1.0).toDouble();
        if (mounted) setState(() => _levels.add(v));
      },
    );
  }

  Future<void> _finish() async {
    await _stt.stop();
    if (!mounted) return;
    Navigator.of(context).pop(_words);
  }

  @override
  void dispose() {
    _stt.cancel();
    super.dispose();
  }

  Widget _transcript() {
    if (_failed) {
      return Text('Microphone is not available.', style: T.head(28, c: C.faint));
    }
    final parts = _words.split(' ').where((w) => w.isNotEmpty).toList();
    if (parts.isEmpty) return Text('Say your question…', style: T.head(32, c: C.faint));
    final split = parts.length > 2 ? parts.length - 2 : 0;
    return Text.rich(TextSpan(children: [
      TextSpan(text: parts.take(split).join(' ') + (split > 0 ? ' ' : ''), style: T.head(32)),
      TextSpan(text: parts.skip(split).join(' ') + (_stt.isListening ? '…' : ''), style: T.head(32, c: C.faint)),
    ]));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Transform.translate(
                    offset: const Offset(-6, 0),
                    child: TopIcon(Icons.close_rounded, onTap: () async {
                      await _stt.cancel();
                      if (context.mounted) Navigator.of(context).pop();
                    }),
                  ),
                  LangToggle(
                    urdu: _urdu,
                    short: true,
                    onChanged: (v) async {
                      setState(() => _urdu = v);
                      if (_ready) {
                        await _stt.cancel();
                        await _listen();
                      }
                    },
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Align(
                alignment: Alignment.centerLeft,
                child: Container(
                  padding: const EdgeInsets.fromLTRB(10, 6, 14, 6),
                  decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(999)),
                  child: Row(mainAxisSize: MainAxisSize.min, children: [
                    const Icon(Icons.description_rounded, size: 16, color: C.muted),
                    const SizedBox(width: 6),
                    Flexible(child: Text(widget.context, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(12, w: FontWeight.w700, c: C.muted))),
                  ]),
                ),
              ),
              const SizedBox(height: 22),
              Row(children: [
                Container(width: 8, height: 8, decoration: BoxDecoration(color: _failed ? C.faint : C.brand, shape: BoxShape.circle)),
                const SizedBox(width: 8),
                Expanded(child: Text(_failed ? 'Unavailable' : 'Listening…', style: T.sans(14, w: FontWeight.w700, c: _failed ? C.muted : C.brand))),
              ]),
              const SizedBox(height: 12),
              Expanded(
                child: SingleChildScrollView(reverse: true, child: SizedBox(width: double.infinity, child: _transcript())),
              ),
              const SizedBox(height: 16),
              _bars(),
              const SizedBox(height: 24),
              Center(
                child: Tap(
                  onTap: _finish,
                  child: Container(
                    width: 88,
                    height: 88,
                    decoration: const BoxDecoration(
                      color: C.red,
                      shape: BoxShape.circle,
                      boxShadow: [BoxShadow(color: C.redTint, spreadRadius: 10)],
                    ),
                    child: Center(
                      child: Container(
                        width: 30,
                        height: 30,
                        decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(8)),
                      ),
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 28),
            ],
          ),
        ),
      ),
    );
  }

  Widget _bars() => SizedBox(
        height: 100,
        child: LayoutBuilder(builder: (context, c) {
          final slots = max(8, (c.maxWidth / 12).floor());
          final shown = _levels.length > slots ? _levels.sublist(_levels.length - slots) : _levels;
          return Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              for (var i = 0; i < slots; i++)
                i < shown.length
                    ? Container(
                        width: 6,
                        height: 10 + 88 * shown[i],
                        decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(3)),
                      )
                    : Container(width: 6, height: 6, decoration: const BoxDecoration(color: Color(0xFFD5D2CB), shape: BoxShape.circle)),
            ],
          );
        }),
      );
}
