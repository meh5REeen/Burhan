import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../clause_format.dart';
import '../models.dart';
import '../services/speaker.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/clause_text.dart';
import '../widgets/common.dart';
import 'original_viewer.dart';
import 'urdu_clause.dart';

class ClauseDetailScreen extends StatefulWidget {
  const ClauseDetailScreen({super.key, required this.doc, required this.clause});
  final LegalDoc doc;
  final Clause clause;
  @override
  State<ClauseDetailScreen> createState() => _ClauseDetailScreenState();
}

class _ClauseDetailScreenState extends State<ClauseDetailScreen> {
  bool _speaking = false;

  Clause get c => widget.clause;
  String get _number => cleanNumber(c.number);
  String get _title => clauseTitle(title: c.title, number: c.number, original: c.original);

  @override
  void dispose() {
    Speaker.instance.stop();
    super.dispose();
  }

  void _speak() {
    if (_speaking) {
      Speaker.instance.stop();
      setState(() => _speaking = false);
      return;
    }
    setState(() => _speaking = true);
    Speaker.instance.speak('$_title. ${c.meaning ?? c.summary}', onDone: () {
      if (mounted) setState(() => _speaking = false);
    });
  }

  Widget _label(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: Text(text, style: T.label(s: 11)),
      );

  @override
  Widget build(BuildContext context) {
    final tint = c.risk == Risk.none ? C.surface : c.risk.tint;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            TopBar(trailing: [
              TopIcon(_speaking ? Icons.volume_off_outlined : Icons.volume_up_outlined, onTap: _speak),
              TopIcon(Icons.translate, onTap: () {
                Navigator.of(context).push(MaterialPageRoute(builder: (_) => UrduClauseScreen(clause: c)));
              }),
            ]),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(22, 4, 22, 32),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Header: where the clause is, what it is about, how risky it is.
                    Text('CLAUSE $_number  ·  PAGE ${c.page}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label(s: 11.5)),
                    const SizedBox(height: 10),
                    Text(_title, style: T.head(27)),
                    if (c.risk != Risk.none) ...[
                      const SizedBox(height: 14),
                      RiskPill(c.risk),
                    ],
                    if (c.meaning != null) ...[
                      const SizedBox(height: 28),
                      _label('WHAT IT MEANS'),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.fromLTRB(18, 16, 18, 17),
                        decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(14)),
                        child: Text(c.meaning!, style: T.sans(17, h: 1.45)),
                      ),
                    ],
                    if (c.atStake != null) ...[
                      const SizedBox(height: 28),
                      _label('AT STAKE'),
                      Text(c.atStake!, style: T.head(34)),
                      if ((c.atStakeNote ?? '').isNotEmpty) ...[
                        const SizedBox(height: 6),
                        Text(c.atStakeNote!, style: T.sans(15, c: C.muted, h: 1.35)),
                      ],
                    ],
                    if (c.original.isNotEmpty) ...[
                      const SizedBox(height: 30),
                      Padding(
                        padding: const EdgeInsets.only(left: 14, right: 14),
                        child: Tag('ORIGINAL TEXT · PAGE ${c.page}', color: const Color(0xFFF4F3EE)),
                      ),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.fromLTRB(18, 18, 18, 20),
                        decoration: BoxDecoration(
                          color: const Color(0xFFF4F3EE),
                          borderRadius: BorderRadius.circular(16),
                          border: Border.all(color: Colors.black.withOpacity(0.05)),
                        ),
                        child: ClauseText(c.original),
                      ),
                    ],
                    if (c.questions.isNotEmpty) ...[
                      const SizedBox(height: 30),
                      _label('ASK BEFORE SIGNING'),
                      for (var i = 0; i < c.questions.length; i++)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Container(
                                width: 24,
                                height: 24,
                                margin: const EdgeInsets.only(right: 12, top: 1),
                                alignment: Alignment.center,
                                decoration: const BoxDecoration(color: C.ink, shape: BoxShape.circle),
                                child: Fit(Text('${i + 1}', style: T.sans(12.5, w: FontWeight.w800, c: Colors.white)), alignment: Alignment.center),
                              ),
                              Expanded(child: Text(c.questions[i], style: T.sans(16.5, h: 1.35))),
                            ],
                          ),
                        ),
                    ],
                    if (c.source != null) ...[
                      const SizedBox(height: 22),
                      _label('SOURCE'),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Padding(
                            padding: EdgeInsets.only(top: 2, right: 10),
                            child: Icon(Icons.account_balance_outlined, size: 19, color: C.muted),
                          ),
                          Expanded(child: Text(c.source!, style: T.sans(16, w: FontWeight.w700, h: 1.35))),
                        ],
                      ),
                      if (c.sourceVerified) ...[
                        const SizedBox(height: 8),
                        Row(children: [
                          const Icon(Icons.check_circle_outline, size: 18, color: C.green),
                          const SizedBox(width: 8),
                          Expanded(child: Text('Matches official text', style: T.sans(14.5, w: FontWeight.w600, c: C.green))),
                        ]),
                      ],
                    ],
                    const SizedBox(height: 28),
                    ULink('Read it in the full document', onTap: () {
                      Navigator.of(context).push(MaterialPageRoute(builder: (_) => OriginalViewerScreen(doc: widget.doc, jumpToRef: c.ref)));
                    }),
                    const SizedBox(height: 26),
                    BigButton('Ask about this clause', onTap: () {
                      context.read<AppState>().openAsk(context, widget.doc, question: 'Tell me about clause $_number, ${_title.toLowerCase()}.');
                    }),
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
