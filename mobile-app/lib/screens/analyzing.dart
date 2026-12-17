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

    final failed = doc.status == DocStatus.failed;

    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: TopBar(close: true, onBack: () => Navigator.of(context).popUntil((r) => r.isFirst)),
            ),
            Expanded(
              child: FillScroll(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                top: Column(
                  children: [
                    const SizedBox(height: 14),
                    if (failed) ...[
                      const IconTile(Icons.error_rounded, bg: C.redTint, color: C.red, size: 84, iconSize: 40),
                      const SizedBox(height: 20),
                      Text('We couldn’t finish this document', textAlign: TextAlign.center, style: T.sans(20, w: FontWeight.w700, ls: -0.3, h: 1.25)),
                      const SizedBox(height: 6),
                      Text(doc.error ?? 'We could not analyse this document. Try again.', textAlign: TextAlign.center, style: T.sans(15, c: C.muted, h: 1.45)),
                    ] else ...[
                      ProgressRing(
                        value: v,
                        size: 180,
                        child: Text('$pct%', style: T.sans(44, w: FontWeight.w800, ls: -1.5)),
                      ),
                      const SizedBox(height: 20),
                      Text('Reading your ${doc.kind == DocKind.agreement || doc.kind == DocKind.other ? 'document' : 'letter'}', style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
                      const SizedBox(height: 4),
                      Text(
                        '${doc.title} · ${doc.pages} ${doc.pages == 1 ? 'page' : 'pages'}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: T.sans(15, c: C.muted),
                      ),
                    ],
                    const SizedBox(height: 22),
                    AppCard(
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      child: Column(children: [
                        _step(0, stage, readLabel, failed),
                        const Divider(height: 1, thickness: 1, color: C.line),
                        _step(1, stage, 'Finding clauses', failed),
                        const Divider(height: 1, thickness: 1, color: C.line),
                        _step(2, stage, 'Checking Pakistani law', failed),
                      ]),
                    ),
                  ],
                ),
                bottom: Padding(
                  padding: const EdgeInsets.only(top: 16, bottom: 8),
                  child: Text(
                    failed ? '' : 'Keep using BURHAN — this continues in the background.',
                    textAlign: TextAlign.center,
                    style: T.sans(13, c: C.muted, h: 1.4),
                  ),
                ),
              ),
            ),
            // Always on screen, whatever the text size.
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (failed) ...[
                    BigButton('Try again', icon: Icons.refresh_rounded, onTap: () => s.retry(doc)),
                    const SizedBox(height: 8),
                  ],
                  BigButton('Back to Home', light: true, onTap: () {
                    s.setTab(0);
                    Navigator.of(context).popUntil((r) => r.isFirst);
                  }),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// One line of the checklist: done (green tick), running (spinner), waiting (grey dot) or, when the
  /// whole analysis failed, the step it stopped at in coral.
  Widget _step(int i, int stage, String label, bool failed) {
    final done = i < stage;
    final active = i == stage;
    final stopped = failed && active;
    return SizedBox(
      height: 52,
      child: Row(
        children: [
          SizedBox(
            width: 24,
            height: 24,
            child: done
                ? const Icon(Icons.check_circle_rounded, size: 24, color: C.safe)
                : stopped
                    ? const Icon(Icons.error_rounded, size: 24, color: C.red)
                    : active
                        ? const Padding(
                            padding: EdgeInsets.all(2),
                            child: CircularProgressIndicator(strokeWidth: 2.4, color: C.brand, backgroundColor: Color(0xFFE0DED8)),
                          )
                        : const Icon(Icons.radio_button_unchecked_rounded, size: 24, color: C.faint),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Text(
              label,
              style: T.sans(15, w: done || active ? FontWeight.w600 : FontWeight.w400, c: stopped ? C.red : (done || active ? C.ink : C.muted)),
            ),
          ),
        ],
      ),
    );
  }
}
