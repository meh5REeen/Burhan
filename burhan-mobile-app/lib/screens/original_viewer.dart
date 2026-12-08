import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../clause_format.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

class OriginalViewerScreen extends StatefulWidget {
  const OriginalViewerScreen({super.key, required this.doc, this.jumpToRef});
  final LegalDoc doc;
  final String? jumpToRef;
  @override
  State<OriginalViewerScreen> createState() => _OriginalViewerScreenState();
}

class _OriginalViewerScreenState extends State<OriginalViewerScreen> {
  int _mode = 1;
  int _page = 1;
  String? _selected;
  List<OriginalPara> _paras = [];
  Analysis? _analysis;
  bool _loading = true;
  String? _error;

  int _count = 1;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final repo = context.read<AppState>().repo;
    try {
      _count = await repo.originalPageCount(widget.doc.id);
      if (_count < 1) _count = 1;
      _analysis ??= await repo.analysis(widget.doc.id);
      final ref = widget.jumpToRef;
      if (ref != null) {
        final c = _analysis!.clauseByRef(ref);
        if (c != null) {
          _page = c.page.clamp(1, _count).toInt();
          _selected = ref;
        }
      }
      final p = await repo.originalPage(widget.doc.id, _page);
      if (!mounted) return;
      setState(() {
        _paras = p;
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '$e';
      });
    }
  }

  Future<void> _go(int page) async {
    if (page < 1 || page > _count) return;
    final repo = context.read<AppState>().repo;
    setState(() {
      _page = page;
      _selected = null;
      _loading = true;
    });
    try {
      final p = await repo.originalPage(widget.doc.id, page);
      if (!mounted) return;
      setState(() {
        _paras = p;
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '$e';
      });
    }
  }

  void _jump() {
    final a = _analysis;
    if (a == null) return;
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: Colors.white,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(24))),
      builder: (ctx) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * 0.6),
          child: ListView(
            padding: const EdgeInsets.fromLTRB(24, 20, 24, 20),
            shrinkWrap: true,
            children: [
              Text('Jump to clause', style: T.head(24)),
              const SizedBox(height: 12),
              for (final c in a.clauses)
                Tap(
                  onTap: () {
                    Navigator.pop(ctx);
                    _go(c.page).then((_) {
                      if (mounted) setState(() => _selected = c.ref);
                    });
                  },
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 12),
                    child: Row(children: [
                      SizedBox(width: 44, child: Fit(Text(c.number, maxLines: 1, style: T.sans(17, w: FontWeight.w800)))),
                      Expanded(child: Text(c.title, style: T.sans(17, w: FontWeight.w600))),
                      const SizedBox(width: 8),
                      Text('p. ${c.page}', style: T.sans(14, c: C.muted)),
                    ]),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            TopBar(
              title: 'Original',
              trailing: [
                Padding(
                  padding: const EdgeInsets.only(right: 24),
                  child: Text('$_page / $_count', style: T.sans(16, w: FontWeight.w700)),
                ),
              ],
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 14),
              child: SegBar(items: const ['Original', 'Highlights', 'Simple'], index: _mode, onChanged: (i) => setState(() => _mode = i)),
            ),
            Expanded(
              child: Container(
                width: double.infinity,
                color: const Color(0xFFF7F6F3),
                padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
                child: Container(
                  decoration: BoxDecoration(
                    color: Colors.white,
                    border: Border.all(color: C.line),
                    borderRadius: const BorderRadius.vertical(top: Radius.circular(4)),
                  ),
                  child: _loading
                      ? const Center(child: CircularProgressIndicator(color: C.ink))
                      : _error != null
                          ? Center(
                              child: Padding(
                                padding: const EdgeInsets.all(24),
                                child: Text(_error!, textAlign: TextAlign.center, style: T.sans(16, c: C.red, h: 1.35)),
                              ),
                            )
                          : _paras.isEmpty
                              ? Center(child: Text('No text found on this page.', style: T.sans(16, c: C.muted)))
                              : ListView(
                                  padding: const EdgeInsets.fromLTRB(14, 28, 18, 40),
                                  children: [for (final p in _paras) _para(p)],
                                ),
                ),
              ),
            ),
            Container(
              decoration: const BoxDecoration(border: Border(top: BorderSide(color: C.line))),
              height: 62,
              child: Row(
                children: [
                  Opacity(opacity: _page > 1 ? 1 : 0.3, child: TopIcon(Icons.chevron_left, onTap: () => _go(_page - 1))),
                  Expanded(
                    child: Tap(
                      onTap: _jump,
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Flexible(child: Text('Jump to clause', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700))),
                          const SizedBox(width: 6),
                          const Icon(Icons.keyboard_arrow_down, size: 22),
                        ],
                      ),
                    ),
                  ),
                  Opacity(opacity: _page < _count ? 1 : 0.3, child: TopIcon(Icons.chevron_right, onTap: () => _go(_page + 1))),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _para(OriginalPara p) {
    final selected = _selected == p.number;
    Color? bg;
    Color? line;
    if (_mode == 1) {
      if (selected) {
        bg = const Color(0xFFE3E2DE);
      } else if (p.risk == Risk.high) {
        bg = C.redTint;
        line = C.red;
      } else if (p.risk == Risk.medium) {
        bg = C.amberTint;
        line = C.amber;
      }
    }
    final style = _mode == 2 ? T.sans(16.5, h: 1.45) : T.serif(17, h: 1.55);
    final text = _mode == 2 ? p.simple : paragraphText(p.text, p.number, hasHeading: p.heading != null);
    final body = Text.rich(
      TextSpan(
        text: text,
        style: style.copyWith(
          backgroundColor: bg,
          decoration: line != null ? TextDecoration.underline : TextDecoration.none,
          decorationColor: line,
          decorationThickness: 1.6,
        ),
      ),
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (p.heading != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 14, left: 8),
              child: Text(p.heading!, style: T.serif(17, w: FontWeight.w700)),
            ),
          Tap(
            onTap: () => setState(() => _selected = selected ? null : p.number),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 14,
                  child: Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: p.risk == Risk.none || _mode == 0 ? null : RiskBars(p.risk, scale: 0.55),
                  ),
                ),
                SizedBox(width: 48, child: Padding(padding: const EdgeInsets.only(left: 6), child: Fit(Text(p.number, maxLines: 1, style: T.serif(17, w: FontWeight.w700, h: 1.55))))),
                Expanded(child: body),
              ],
            ),
          ),
          if (selected)
            Padding(
              padding: const EdgeInsets.only(top: 8, left: 50),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(left: 70),
                    child: CustomPaint(size: const Size(14, 7), painter: _Caret()),
                  ),
                  Tap(
                    onTap: () => context.read<AppState>().openAsk(context, widget.doc, question: 'Explain clause ${p.number}.'),
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
                      decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(12)),
                      child: Row(mainAxisSize: MainAxisSize.min, children: [
                        const Icon(Icons.speaker_notes_outlined, size: 20, color: Colors.white),
                        const SizedBox(width: 10),
                        Text('Ask BURHAN', style: T.sans(16, w: FontWeight.w700, c: Colors.white)),
                      ]),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _Caret extends CustomPainter {
  @override
  void paint(Canvas canvas, Size s) {
    final p = Path()
      ..moveTo(0, s.height)
      ..lineTo(s.width / 2, 0)
      ..lineTo(s.width, s.height)
      ..close();
    canvas.drawPath(p, Paint()..color = C.ink);
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}
