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
      return Scaffold(body: SafeArea(child: Column(children: [const TopBar(close: true), const Expanded(child: Center(child: CircularProgressIndicator(color: C.ink)))])));
    }
    if (_finished) return _result();
    final q = _qs[_i];
    final answered = _picked != null;
    final right = _picked == q.correct;
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                height: 56,
                child: Row(
                  children: [
                    Transform.translate(offset: const Offset(-14, 0), child: TopIcon(Icons.close, onTap: () => Navigator.of(context).pop())),
                    Expanded(
                      child: Row(
                        children: [
                          for (var k = 0; k < _qs.length; k++)
                            Expanded(
                              child: Container(
                                height: 3.5,
                                margin: EdgeInsets.only(right: k == _qs.length - 1 ? 0 : 4),
                                decoration: BoxDecoration(color: k <= _i ? C.ink : const Color(0xFFE0DED8), borderRadius: BorderRadius.circular(2)),
                              ),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 14),
                    Text('${_i + 1}/${_qs.length}', style: T.sans(14.5, w: FontWeight.w700)),
                  ],
                ),
              ),
              Expanded(
                child: SingleChildScrollView(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const SizedBox(height: 20),
                      Text(q.question, style: T.head(33)),
                      const SizedBox(height: 28),
                      for (var k = 0; k < q.options.length; k++) _option(q, k),
                      if (answered) ...[
                        const SizedBox(height: 14),
                        Text(right ? 'Right.' : 'Not quite.', style: T.head(25, c: right ? C.green : C.red, w: FontWeight.w700)),
                        const SizedBox(height: 8),
                        Text(q.explanation, style: T.sans(17, h: 1.4)),
                        const SizedBox(height: 12),
                        ULink(_refText(q.ref), size: 15.5),
                        const SizedBox(height: 16),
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
    final bg = isRight ? C.greenTint : (isWrongPick ? C.redTint : C.surface);
    final border = isRight ? C.green : (isWrongPick ? C.red : Colors.transparent);
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Tap(
        onTap: answered
            ? null
            : () => setState(() {
                  _picked = k;
                  if (k == q.correct) _score++;
                }),
        child: Container(
          constraints: const BoxConstraints(minHeight: 62),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(12), border: Border.all(color: border, width: 1.6)),
          child: Row(
            children: [
              SizedBox(width: 34, child: Text(String.fromCharCode(65 + k), style: T.sans(16, w: FontWeight.w700, c: C.muted))),
              Expanded(
                child: Text(q.options[k], style: T.sans(18, w: isRight || isWrongPick ? FontWeight.w700 : FontWeight.w500, ls: -0.2)),
              ),
              if (isRight) const Icon(Icons.check_circle, color: C.green, size: 26),
              if (isWrongPick) const Icon(Icons.cancel, color: C.red, size: 26),
            ],
          ),
        ),
      ),
    );
  }

  Widget _result() => Scaffold(
        body: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const SizedBox(height: 56),
                const Spacer(),
                Fit(Text('$_score/${_qs.length}', maxLines: 1, style: T.head(120).copyWith(letterSpacing: -7, height: 0.95))),
                const SizedBox(height: 10),
                Text('correct answers', style: T.sans(22, w: FontWeight.w600)),
                const Spacer(),
                BigButton('Done', onTap: () => Navigator.of(context).pop()),
              ],
            ),
          ),
        ),
      );
}

/// Quiz answers point at a clause; show "Clause 15", not the server's internal id.
String _refText(String ref) {
  final r = refLabel(ref);
  return RegExp(r'^\d').hasMatch(r) ? 'Clause $r' : r;
}
