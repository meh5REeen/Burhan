import 'dart:math';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'results.dart';

class AnalyzingScreen extends StatefulWidget {
  const AnalyzingScreen({super.key, required this.doc});
  final LegalDoc doc;
  @override
  State<AnalyzingScreen> createState() => _AnalyzingScreenState();
}

class _AnalyzingScreenState extends State<AnalyzingScreen> {
  bool _opened = false;

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    final doc = s.byId(widget.doc.id) ?? widget.doc;
    final v = doc.status == DocStatus.ready ? 1.0 : s.progressOf(doc).value.clamp(0.0, 1.0).toDouble();
    final pct = (v * 100).floor();

    if (v >= 1 && !_opened) {
      _opened = true;
      WidgetsBinding.instance.addPostFrameCallback((_) async {
        await Future.delayed(const Duration(milliseconds: 500));
        if (!mounted) return;
        Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => ResultsScreen(doc: doc)));
      });
    }

    // The server's stages: reading pages 0.02-0.35, finding clauses 0.38-0.50, law check and explanations 0.52-0.98.
    final stage = v >= 1 ? 3 : (v < 0.36 ? 0 : (v < 0.51 ? 1 : 2));
    // While pages are read the server reports each finished page, so the step can say which one is being read.
    final pagesDone = doc.pages > 0 ? ((v - 0.02) / 0.33 * doc.pages).floor().clamp(0, doc.pages) : 0;
    final readLabel = stage > 0
        ? '${doc.pages} ${doc.pages == 1 ? 'page' : 'pages'} read'
        : (doc.pages > 1 ? 'Reading page ${(pagesDone + 1).clamp(1, doc.pages)} of ${doc.pages}' : 'Reading the pages');

    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 24),
              child: Align(
                alignment: Alignment.centerLeft,
                child: TopBar(close: true, onBack: () => Navigator.of(context).popUntil((r) => r.isFirst)),
              ),
            ),
            Expanded(
              child: FillScroll(
                padding: const EdgeInsets.symmetric(horizontal: 24),
                top: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const SizedBox(height: 26),
                    Tag(doc.kind.fullLabel, color: doc.kind.tint),
                    // The number shrinks to fit (e.g. "100") instead of running off the screen.
                    Fit(
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('$pct', style: T.head(190).copyWith(height: 0.95, letterSpacing: -12)),
                          Padding(
                            padding: const EdgeInsets.only(top: 14, left: 4),
                            child: Text('%', style: T.head(54).copyWith(letterSpacing: -2)),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        for (var i = 0; i < 3; i++) ...[
                          if (i > 0) const SizedBox(width: 6),
                          Expanded(
                            child: Container(
                              height: 4,
                              alignment: Alignment.centerLeft,
                              decoration: BoxDecoration(color: const Color(0xFFE0DED8), borderRadius: BorderRadius.circular(2)),
                              child: FractionallySizedBox(
                                widthFactor: max(0.0, min(1.0, v * 3 - i)),
                                child: Container(decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(2))),
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 32),
                    _step(0, stage, readLabel),
                    _step(1, stage, 'Finding clauses'),
                    _step(2, stage, 'Checking Pakistani law'),
                    if (doc.status == DocStatus.failed) ...[
                      Text(doc.error ?? 'We could not analyse this document.', style: T.sans(16, c: C.red, h: 1.35)),
                      const SizedBox(height: 16),
                      BigButton('Try again', onTap: () => s.retry(doc)),
                      const SizedBox(height: 16),
                    ],
                  ],
                ),
                bottom: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const SizedBox(height: 16),
                    Text('Keep using BURHAN — this continues in the background.', style: T.sans(15.5, c: C.muted, h: 1.35)),
                    const SizedBox(height: 8),
                  ],
                ),
              ),
            ),
            // Always on screen, whatever the text size.
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 8, 24, 16),
              child: BigButton('Back to Home', light: true, onTap: () {
                s.setTab(0);
                Navigator.of(context).popUntil((r) => r.isFirst);
              }),
            ),
          ],
        ),
      ),
    );
  }

  Widget _step(int i, int stage, String label) {
    final done = i < stage;
    final active = i == stage;
    return Padding(
      padding: const EdgeInsets.only(bottom: 20),
      child: Row(
        children: [
          SizedBox(
            width: 24,
            height: 24,
            child: done
                ? const Icon(Icons.check_circle, size: 24, color: C.ink)
                : active
                    ? const Padding(
                        padding: EdgeInsets.all(2),
                        child: CircularProgressIndicator(strokeWidth: 2.4, color: C.ink, backgroundColor: Color(0xFFE0DED8)),
                      )
                    : Center(
                        child: Container(width: 7, height: 7, decoration: const BoxDecoration(color: C.faint, shape: BoxShape.circle))),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Text(
              label,
              style: T.sans(19, w: done || active ? FontWeight.w700 : FontWeight.w400, c: done || active ? C.ink : C.muted, ls: -0.3),
            ),
          ),
        ],
      ),
    );
  }
}
