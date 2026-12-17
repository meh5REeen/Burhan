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
      ..showSnackBar(SnackBar(content: Text('Copied', style: T.sans(14, c: Colors.white)), backgroundColor: C.ink, behavior: SnackBarBehavior.floating, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.sm))));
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
            TopBar(title: 'Clause ${c.number}', trailing: [TopIcon(Icons.share_rounded, onTap: _copy)]),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 4, 20, 14),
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
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    AppCard(
                      color: C.surface,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Original · English', style: T.label()),
                          const SizedBox(height: 8),
                          ClauseText(c.original),
                        ],
                      ),
                    ),
                    const SizedBox(height: 10),
                    if (urdu && c.urdu != null) ...[
                      AppCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            Text('آسان الفاظ میں', style: T.urdu(24, w: FontWeight.w700, h: 1.8), textDirection: TextDirection.rtl),
                            Text(c.urdu!, style: T.urdu(19, h: 2.1), textDirection: TextDirection.rtl, textAlign: TextAlign.right),
                            if (c.source != null) ...[
                              const SizedBox(height: 10),
                              Row(
                                mainAxisAlignment: MainAxisAlignment.end,
                                children: [
                                  Flexible(
                                    child: StatusChip(c.source!, icon: Icons.verified_rounded, color: C.safe, bg: C.greenTint),
                                  ),
                                ],
                              ),
                            ],
                          ],
                        ),
                      ),
                    ] else ...[
                      AppCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('In plain words', style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
                            const SizedBox(height: 8),
                            Text(c.meaning ?? c.summary, style: T.sans(15, h: 1.5)),
                            if (c.source != null) ...[
                              const SizedBox(height: 12),
                              Align(
                                alignment: Alignment.centerLeft,
                                child: StatusChip('Source: ${c.source!}', icon: Icons.verified_rounded, color: C.safe, bg: C.greenTint),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
              child: Container(
                height: 72,
                padding: const EdgeInsets.symmetric(horizontal: 12),
                decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.lg)),
                child: Row(
                  children: [
                    Tap(
                      onTap: _toggle,
                      child: Container(
                        width: 48,
                        height: 48,
                        decoration: const BoxDecoration(color: C.brand, shape: BoxShape.circle),
                        child: Icon(_playing ? Icons.pause_rounded : Icons.play_arrow_rounded, color: Colors.white, size: 28),
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(child: Wave(progress: c.audioSeconds == 0 ? 0 : _elapsed / c.audioSeconds, height: 36)),
                    const SizedBox(width: 16),
                    Text('$mm:$ss', style: T.sans(13, w: FontWeight.w700)),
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
