import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../models.dart';
import '../services/speaker.dart';
import '../theme.dart';
import '../widgets/clause_text.dart';
import '../widgets/common.dart';

class UrduClauseScreen extends StatefulWidget {
  const UrduClauseScreen({super.key, required this.clause});
  final Clause clause;
  @override
  State<UrduClauseScreen> createState() => _UrduClauseScreenState();
}

class _UrduClauseScreenState extends State<UrduClauseScreen> {
  int _lang = 1;
  bool _playing = false;
  int _elapsed = 0;
  Timer? _timer;

  Clause get c => widget.clause;

  @override
  void dispose() {
    _timer?.cancel();
    Speaker.instance.stop();
    super.dispose();
  }

  void _toggle() {
    if (_playing) {
      _stop();
      return;
    }
    setState(() {
      _playing = true;
      _elapsed = 0;
    });
    final urdu = _lang == 1 && c.urdu != null;
    Speaker.instance.speak(urdu ? c.urdu! : (c.meaning ?? c.summary), lang: urdu ? 'ur-PK' : 'en-US', onDone: _stop);
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      setState(() => _elapsed = (_elapsed + 1).clamp(0, c.audioSeconds).toInt());
    });
  }

  void _copy() {
    final text = _lang == 1 && c.urdu != null ? c.urdu! : (c.meaning ?? c.summary);
    Clipboard.setData(ClipboardData(text: 'Clause ${c.number}: ${c.title}\n$text'));
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text('Copied', style: T.sans(14, c: Colors.white)), backgroundColor: C.ink));
  }

  void _stop() {
    _timer?.cancel();
    Speaker.instance.stop();
    if (mounted) {
      setState(() {
        _playing = false;
        _elapsed = 0;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final remaining = c.audioSeconds - _elapsed;
    final mm = (remaining ~/ 60).toString();
    final ss = (remaining % 60).toString().padLeft(2, '0');
    final urdu = _lang == 1;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            TopBar(title: 'Clause ${c.number}', trailing: [TopIcon(Icons.share_outlined, onTap: _copy)]),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 18),
              child: SegBar(
                items: const ['English', 'اردو'],
                index: _lang,
                onChanged: (i) {
                  _stop();
                  setState(() => _lang = i);
                },
              ),
            ),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(padding: const EdgeInsets.only(left: 14), child: const Tag('ORIGINAL · ENGLISH')),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(20),
                      decoration: BoxDecoration(
                        color: C.surface,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: Colors.black.withOpacity(0.05)),
                      ),
                      child: ClauseText(c.original),
                    ),
                    const SizedBox(height: 34),
                    if (urdu && c.urdu != null) ...[
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            Text('آسان الفاظ میں', style: T.urdu(30, w: FontWeight.w700, h: 1.7), textDirection: TextDirection.rtl),
                            const SizedBox(height: 6),
                            Text(c.urdu!, style: T.urdu(20, h: 2.15), textDirection: TextDirection.rtl, textAlign: TextAlign.right),
                            const SizedBox(height: 18),
                            if (c.source != null)
                              Row(
                                mainAxisAlignment: MainAxisAlignment.end,
                                children: [
                                  Flexible(child: Text(c.source!, textAlign: TextAlign.right, style: T.sans(14.5, w: FontWeight.w600, c: C.green))),
                                  const SizedBox(width: 6),
                                  Text(':حوالہ', style: T.urdu(15, c: C.green, h: 1.6), textDirection: TextDirection.rtl),
                                  const SizedBox(width: 8),
                                  const Icon(Icons.check_circle_outline, size: 20, color: C.green),
                                ],
                              ),
                          ],
                        ),
                      ),
                    ] else ...[
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('In plain words', style: T.head(30)),
                            const SizedBox(height: 12),
                            Text(c.meaning ?? c.summary, style: T.sans(19, h: 1.4)),
                            const SizedBox(height: 18),
                            if (c.source != null)
                              Row(children: [
                                const Icon(Icons.check_circle_outline, size: 20, color: C.green),
                                const SizedBox(width: 8),
                                Expanded(child: Text('Source: ${c.source!}', style: T.sans(14.5, w: FontWeight.w600, c: C.green))),
                              ]),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
              child: Container(
                height: 76,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(16)),
                child: Row(
                  children: [
                    Tap(
                      onTap: _toggle,
                      child: Container(
                        width: 54,
                        height: 54,
                        decoration: const BoxDecoration(color: C.ink, shape: BoxShape.circle),
                        child: Icon(_playing ? Icons.pause : Icons.play_arrow, color: Colors.white, size: 30),
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(child: Wave(progress: c.audioSeconds == 0 ? 0 : _elapsed / c.audioSeconds, height: 36)),
                    const SizedBox(width: 16),
                    Text('$mm:$ss', style: T.sans(16, w: FontWeight.w700)),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
