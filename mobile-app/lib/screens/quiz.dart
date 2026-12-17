import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

class QuizScreen extends StatefulWidget {
  const QuizScreen({super.key, required this.doc});
  final LegalDoc doc;
  @override
  State<QuizScreen> createState() => _QuizScreenState();
}

class _QuizScreenState extends State<QuizScreen> {
  List<QuizQuestion> _qs = [];
  int _i = 0;
  int? _picked;
  int _score = 0;
  bool _finished = false;

  @override
  void initState() {
    super.initState();
    context.read<AppState>().repo.quiz(widget.doc.id).then((q) {
      if (mounted) setState(() => _qs = q);
    });
  }

  void _next() {
    if (_i == _qs.length - 1) {
      setState(() => _finished = true);
      return;
    }
    setState(() {
      _i++;
      _picked = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_qs.isEmpty) {
      return Scaffold(body: SafeArea(child: Column(children: [const TopBar(close: true), const Expanded(child: Center(child: CircularProgressIndicator(color: C.brand)))])));
    }
    if (_finished) return _result();
    final q = _qs[_i];
    final answered = _picked != null;
    final right = _picked == q.correct;
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                height: 56,
                child: Row(
                  children: [
                    Transform.translate(offset: const Offset(-6, 0), child: TopIcon(Icons.close_rounded, onTap: () => Navigator.of(context).pop())),
                    Expanded(
                      child: Container(
                        height: 6,
                        decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(999)),
                        alignment: Alignment.centerLeft,
                        child: FractionallySizedBox(
                          widthFactor: (_i + (answered ? 1 : 0)) / _qs.length,
                          child: Container(decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(999))),
                        ),
                      ),
                    ),
                    const SizedBox(width: 14),
                    Text('${_i + 1}/${_qs.length}', style: T.sans(13, w: FontWeight.w700)),
                  ],
                ),
              ),
              Expanded(
                child: SingleChildScrollView(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const SizedBox(height: 12),
                      Text(q.question, style: T.head(28)),
                      const SizedBox(height: 22),
                      for (var k = 0; k < q.options.length; k++) _option(q, k),
                      if (answered) ...[
                        const SizedBox(height: 6),
                        AppCard(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(right ? 'Right.' : 'Not quite.', style: T.sans(17, w: FontWeight.w700, c: right ? C.safe : C.red)),
                              const SizedBox(height: 4),
                              Text(q.explanation, style: T.sans(15, h: 1.45)),
                              const SizedBox(height: 8),
                              ULink(_refText(q.ref), size: 14),
                            ],
                          ),
                        ),
                        const SizedBox(height: 12),
                      ],
                    ],
                  ),
                ),
              ),
              BigButton(_i == _qs.length - 1 ? 'Finish' : 'Next question', enabled: answered, onTap: _next),
            ],
          ),
        ),
      ),
    );
  }

  Widget _option(QuizQuestion q, int k) {
    final answered = _picked != null;
    final isRight = answered && k == q.correct;
    final isWrongPick = answered && k == _picked && k != q.correct;
    final bg = isRight ? C.greenTint : (isWrongPick ? C.redTint : C.paper);
    final border = isRight ? C.safe : (isWrongPick ? C.red : Colors.transparent);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Tap(
        onTap: answered
            ? null
            : () => setState(() {
                  _picked = k;
                  if (k == q.correct) _score++;
                }),
        child: Container(
          constraints: const BoxConstraints(minHeight: 58),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(R.md), border: Border.all(color: border, width: 2)),
          child: Row(
            children: [
              SizedBox(width: 30, child: Text(String.fromCharCode(65 + k), style: T.sans(15, w: FontWeight.w700, c: isRight ? C.safe : (isWrongPick ? C.red : C.muted)))),
              Expanded(
                child: Text(q.options[k], style: T.sans(15, w: isRight || isWrongPick ? FontWeight.w700 : FontWeight.w500, h: 1.3)),
              ),
              if (isRight) const Icon(Icons.check_circle_rounded, color: C.safe, size: 24),
              if (isWrongPick) const Icon(Icons.cancel_rounded, color: C.red, size: 24),
            ],
          ),
        ),
      ),
    );
  }

  Widget _result() {
    final n = _qs.length;
    final share = n == 0 ? 0.0 : _score / n;
    final (title, color) = share >= 0.75
        ? ('Nicely done', C.safe)
        : share >= 0.5
            ? ('Good effort', C.amber)
            : ('Worth another look', C.red);
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: 56),
              const Spacer(),
              Center(
                child: ProgressRing(
                  value: share,
                  size: 160,
                  color: color,
                  child: Text('$_score/$n', style: T.sans(40, w: FontWeight.w800, ls: -1.5)),
                ),
              ),
              const SizedBox(height: 22),
              Text(title, textAlign: TextAlign.center, style: T.head(28)),
              const SizedBox(height: 6),
              Text('You got $_score of $n answers right.', textAlign: TextAlign.center, style: T.sans(15, c: C.muted, h: 1.45)),
              const Spacer(),
              BigButton('Done', onTap: () => Navigator.of(context).pop()),
            ],
          ),
        ),
      ),
    );
  }
}

/// Quiz answers point at a clause; show "Clause 15", not the server's internal id.
String _refText(String ref) {
  final r = refLabel(ref);
  return RegExp(r'^\d').hasMatch(r) ? 'Clause $r' : r;
}
