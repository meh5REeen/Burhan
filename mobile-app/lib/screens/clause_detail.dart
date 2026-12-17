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

  @override
  Widget build(BuildContext context) {
    final high = c.risk == Risk.high;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            TopBar(trailing: [
              TopIcon(_speaking ? Icons.volume_off_rounded : Icons.volume_up_rounded, onTap: _speak),
              TopIcon(Icons.translate_rounded, onTap: () {
                Navigator.of(context).push(MaterialPageRoute(builder: (_) => UrduClauseScreen(clause: c)));
              }),
            ]),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Header: where the clause is, what it is about, how risky it is.
                    Text('Clause $_number  ·  Page ${c.page}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, w: FontWeight.w700, c: C.muted)),
                    const SizedBox(height: 4),
                    Text(_title, style: T.head(28)),
                    if (c.risk != Risk.none) ...[
                      const SizedBox(height: 10),
                      Align(alignment: Alignment.centerLeft, child: RiskPill(c.risk)),
                    ],
                    if (c.atStake != null) ...[
                      const SizedBox(height: 16),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(color: high ? C.redTint : C.paper, borderRadius: BorderRadius.circular(R.md)),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('At stake', style: T.label(c: high ? C.redInk : C.muted)),
                            const SizedBox(height: 4),
                            Text(c.atStake!, style: T.head(26, c: high ? C.red : C.ink)),
                            if ((c.atStakeNote ?? '').isNotEmpty) ...[
                              const SizedBox(height: 4),
                              Text(c.atStakeNote!, style: T.sans(13.5, c: high ? const Color(0xFF6E2A1F) : C.muted, h: 1.4)),
                            ],
                          ],
                        ),
                      ),
                    ],
                    if (c.meaning != null) ...[
                      const SizedBox(height: 10),
                      AppCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('What it means', style: T.label()),
                            const SizedBox(height: 6),
                            Text(c.meaning!, style: T.sans(15, h: 1.5)),
                          ],
                        ),
                      ),
                    ],
                    if (c.original.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      AppCard(
                        color: C.surface,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Original text · Page ${c.page}', style: T.label()),
                            const SizedBox(height: 8),
                            ClauseText(c.original),
                          ],
                        ),
                      ),
                    ],
                    if (c.questions.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      AppCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Ask before signing', style: T.label()),
                            const SizedBox(height: 10),
                            for (var i = 0; i < c.questions.length; i++)
                              Padding(
                                padding: EdgeInsets.only(bottom: i == c.questions.length - 1 ? 0 : 10),
                                child: Row(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Container(
                                      width: 24,
                                      height: 24,
                                      margin: const EdgeInsets.only(right: 12, top: 1),
                                      alignment: Alignment.center,
                                      decoration: const BoxDecoration(color: C.brandSoft, shape: BoxShape.circle),
                                      child: Fit(Text('${i + 1}', style: T.sans(12, w: FontWeight.w800, c: C.brand)), alignment: Alignment.center),
                                    ),
                                    Expanded(child: Text(c.questions[i], style: T.sans(15, h: 1.4))),
                                  ],
                                ),
                              ),
                          ],
                        ),
                      ),
                    ],
                    if (c.source != null) ...[
                      const SizedBox(height: 10),
                      AppCard(
                        radius: R.md,
                        padding: const EdgeInsets.all(14),
                        child: Row(
                          children: [
                            const IconTile(Icons.account_balance_rounded, bg: C.greenTint, color: C.safe),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(c.source!, style: T.sans(15, w: FontWeight.w700, h: 1.3)),
                                  if (c.sourceVerified) Text('Matches official text', style: T.sans(13, w: FontWeight.w600, c: C.safe)),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                    const SizedBox(height: 18),
                    Center(
                      child: ULink('Read it in the full document', onTap: () {
                        Navigator.of(context).push(MaterialPageRoute(builder: (_) => OriginalViewerScreen(doc: widget.doc, jumpToRef: c.ref)));
                      }),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
              child: BigButton('Ask about this clause', icon: Icons.forum_rounded, onTap: () {
                context.read<AppState>().openAsk(context, widget.doc, question: 'Tell me about clause $_number, ${_title.toLowerCase()}.');
              }),
            ),
          ],
        ),
      ),
    );
  }
}
