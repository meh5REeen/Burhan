import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../clause_groups.dart';
import '../models.dart';
import '../services/speaker.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'clause_detail.dart';
import 'original_viewer.dart';
import 'quiz.dart';
import 'voice.dart';

class ResultsScreen extends StatefulWidget {
  const ResultsScreen({super.key, required this.doc, this.initialTab = 0});
  final LegalDoc doc;
  final int initialTab;
  @override
  State<ResultsScreen> createState() => _ResultsScreenState();
}

class _ResultsScreenState extends State<ResultsScreen> {
  late int _tab = widget.initialTab;
  late Future<Analysis> _future;
  String _query = '';
  Risk? _riskFilter;
  bool _speaking = false;

  @override
  void initState() {
    super.initState();
    _future = context.read<AppState>().repo.analysis(widget.doc.id);
  }

  @override
  void dispose() {
    Speaker.instance.stop();
    super.dispose();
  }

  void _speak(Analysis a) {
    if (_speaking) {
      Speaker.instance.stop();
      setState(() => _speaking = false);
      return;
    }
    setState(() => _speaking = true);
    Speaker.instance.speak(
      '${widget.doc.title}. ${a.summary}',
      onDone: () {
        if (mounted) setState(() => _speaking = false);
      },
    );
  }

  void _openClause(Analysis a, String ref) {
    final c = a.clauseByRef(ref);
    if (c == null) return;
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => ClauseDetailScreen(doc: widget.doc, clause: c)));
  }

  Future<void> _voice() async {
    final s = context.read<AppState>();
    final text = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => VoiceScreen(context: widget.doc.title.toUpperCase())),
    );
    if (text == null || text.trim().isEmpty || !mounted) return;
    s.openAsk(context, widget.doc, question: text.trim());
  }

  @override
  Widget build(BuildContext context) {
    final doc = widget.doc;
    return Scaffold(
      body: SafeArea(
        child: FutureBuilder<Analysis>(
          future: _future,
          builder: (context, snap) {
            final a = snap.data;
            return Column(
              children: [
                TopBar(
                  trailing: [
                    TopIcon(_speaking ? Icons.volume_off_outlined : Icons.volume_up_outlined, onTap: a == null ? null : () => _speak(a)),
                    PopupMenuButton<String>(
                      color: Colors.white,
                      icon: const Icon(Icons.more_horiz, size: 26),
                      onSelected: (v) {
                        if (v == 'quiz') {
                          Navigator.of(context).push(MaterialPageRoute(builder: (_) => QuizScreen(doc: doc)));
                        } else if (v == 'ask') {
                          context.read<AppState>().openAsk(context, doc);
                        }
                      },
                      itemBuilder: (_) => [
                        PopupMenuItem(value: 'quiz', child: Text('Quiz me', style: T.sans(15, w: FontWeight.w600))),
                        PopupMenuItem(value: 'ask', child: Text('Ask about this letter', style: T.sans(15, w: FontWeight.w600))),
                      ],
                    ),
                    const SizedBox(width: 4),
                  ],
                ),
                Padding(
                  padding: const EdgeInsets.only(left: 24, right: 24),
                  child: Align(alignment: Alignment.centerLeft, child: Tag(doc.kind.tag, color: doc.kind.tint)),
                ),
                Expanded(
                  child: CustomScrollView(
                    slivers: [
                      SliverToBoxAdapter(child: _hero(doc, a)),
                      SliverToBoxAdapter(child: _tabs(a)),
                      if (a != null)
                        ..._body(a)
                      else
                        SliverFillRemaining(
                          hasScrollBody: false,
                          child: Center(
                            child: snap.hasError
                                ? Padding(
                                    padding: const EdgeInsets.all(24),
                                    child: Text('${snap.error}', textAlign: TextAlign.center, style: T.sans(16, c: C.red, h: 1.35)),
                                  )
                                : const CircularProgressIndicator(color: C.ink),
                          ),
                        ),
                    ],
                  ),
                ),
                // Hide the ask bar while typing in the clause search, so the keyboard has room.
                if (MediaQuery.viewInsetsOf(context).bottom == 0) _askBar(),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _hero(LegalDoc doc, Analysis? a) {
    final big = _tab == 0;
    return AnimatedSize(
      duration: const Duration(milliseconds: 200),
      alignment: Alignment.topCenter,
      child: Container(
        width: double.infinity,
        color: doc.kind.tint,
        padding: EdgeInsets.fromLTRB(24, big ? 22 : 18, 24, big ? 12 : 18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(doc.title, style: T.head(big ? 33 : 30)),
            const SizedBox(height: 6),
            Text('${doc.subtitle} · ${doc.pages} pages · ${fmtDate(doc.date)}', style: T.sans(15, c: C.muted)),
            if (big && a != null) ...[
              const SizedBox(height: 14),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 140),
                    child: Fit(Text('${a.flagged}', maxLines: 1, style: T.head(112).copyWith(height: 0.9, letterSpacing: -7))),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('things to look at in ${a.clauses.length} clauses',
                              style: T.sans(20, w: FontWeight.w600, ls: -0.4, h: 1.15)),
                          const SizedBox(height: 10),
                          Row(
                            children: [
                              for (final r in a.strip)
                                Expanded(
                                  child: Container(
                                    height: 22,
                                    margin: const EdgeInsets.only(right: 3),
                                    decoration: BoxDecoration(color: r.color, borderRadius: BorderRadius.circular(3)),
                                  ),
                                ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _tabs(Analysis? a) {
    final List<(String, int?)> items = [
      ('Overview', null),
      ('Clauses', a?.clauses.length),
      ('Risks', a?.flagged),
      ('Original', null),
    ];
    return Container(
      decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: C.line))),
      padding: const EdgeInsets.symmetric(horizontal: 12),
      child: Row(
        children: [
          for (var i = 0; i < items.length; i++)
            Expanded(
              child: Tap(
                onTap: () {
                  if (i == 3) {
                    Navigator.of(context).push(MaterialPageRoute(builder: (_) => OriginalViewerScreen(doc: widget.doc)));
                  } else {
                    setState(() => _tab = i);
                  }
                },
                child: Container(
                  alignment: Alignment.center,
                  padding: const EdgeInsets.fromLTRB(4, 14, 4, 12),
                  decoration: BoxDecoration(
                    border: Border(bottom: BorderSide(color: _tab == i ? C.ink : Colors.transparent, width: 2)),
                  ),
                  child: Fit(
                    Text.rich(
                      TextSpan(children: [
                        TextSpan(text: items[i].$1, style: T.sans(16, w: _tab == i ? FontWeight.w700 : FontWeight.w400)),
                        if (items[i].$2 != null) TextSpan(text: ' ${items[i].$2}', style: T.sans(16, c: _tab == i ? C.ink : C.muted)),
                      ]),
                      maxLines: 1,
                    ),
                    alignment: Alignment.center,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  List<Widget> _body(Analysis a) {
    switch (_tab) {
      case 1:
        return _clauses(a);
      case 2:
        return _risks(a);
      default:
        return _overview(a);
    }
  }

  List<Widget> _overview(Analysis a) => [
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 26, 24, 24),
          sliver: SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('MISSING', style: T.label()),
                const SizedBox(height: 10),
                Text(a.missingTitle, style: T.sans(21, w: FontWeight.w700, ls: -0.5)),
                const SizedBox(height: 4),
                Text(a.missingNote, style: T.sans(16.5, c: C.muted)),
                const SizedBox(height: 34),
                Text('IN SHORT', style: T.label()),
                const SizedBox(height: 10),
                Text(a.summary, style: T.sans(18.5, h: 1.35)),
                const SizedBox(height: 34),
                Row(
                  children: [
                    Expanded(child: Text('CONFIDENCE', style: T.label())),
                    Container(
                      width: 102,
                      height: 4,
                      alignment: Alignment.centerLeft,
                      decoration: BoxDecoration(color: const Color(0xFFE0DED8), borderRadius: BorderRadius.circular(2)),
                      child: FractionallySizedBox(
                        widthFactor: a.confidence,
                        child: Container(decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(2))),
                      ),
                    ),
                    const SizedBox(width: 16),
                    Text('${(a.confidence * 100).round()}%', style: T.sans(15.5, w: FontWeight.w700)),
                  ],
                ),
              ],
            ),
          ),
        ),
      ];

  List<Widget> _risks(Analysis a) {
    var n = 0;
    return [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(24, 22, 24, 24),
        sliver: SliverList(
            delegate: SliverChildListDelegate([
          for (final f in a.findings)
            Padding(
              padding: const EdgeInsets.only(bottom: 30),
              child: f.missing
                  ? Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        SizedBox(
                          width: 62,
                          child: Align(
                            alignment: Alignment.topLeft,
                            child: DashedBox(radius: 6, width: 38, height: 38),
                          ),
                        ),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(f.title, style: T.sans(20, w: FontWeight.w700, ls: -0.4, h: 1.2)),
                              const SizedBox(height: 4),
                              Text(f.detail, style: T.sans(16, c: C.muted)),
                            ],
                          ),
                        ),
                      ],
                    )
                  : Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        SizedBox(
                            width: 62,
                            child: Fit(Text('${++n}', maxLines: 1, style: T.head(46).copyWith(height: 0.95, letterSpacing: -2)))),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Expanded(child: Text(f.title, style: T.sans(20, w: FontWeight.w700, ls: -0.4, h: 1.2))),
                                  const SizedBox(width: 10),
                                  Padding(padding: const EdgeInsets.only(top: 4), child: RiskBars(f.risk)),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(f.detail, style: T.sans(16, c: C.muted, h: 1.35)),
                              const SizedBox(height: 10),
                              ULink('Clause ${a.numberOf(f.ref!)}', size: 15.5, onTap: () => _openClause(a, f.ref!)),
                            ],
                          ),
                        ),
                      ],
                    ),
            ),
        ])),
      ),
    ];
  }

  List<Widget> _clauses(Analysis a) {
    final q = _query.trim().toLowerCase();
    bool match(Clause c) =>
        (_riskFilter == null || c.risk == _riskFilter) &&
        (q.isEmpty ||
            c.title.toLowerCase().contains(q) ||
            c.summary.toLowerCase().contains(q) ||
            c.number.toLowerCase().contains(q));
    final groups = [
      for (final g in groupClauses(a.clauses)) ClauseGroup(g.label, g.clauses.where(match).toList()),
    ].where((g) => g.clauses.isNotEmpty).toList();
    final counts = <Risk, int>{
      for (final r in const [Risk.high, Risk.medium, Risk.low, Risk.safe]) r: a.clauses.where((c) => c.risk == r).length,
    }..removeWhere((_, n) => n == 0);
    return [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(20, 18, 20, 24),
        sliver: SliverList(
            delegate: SliverChildListDelegate([
          Container(
            height: 50,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(12)),
            child: Row(children: [
              const Icon(Icons.search, size: 22, color: C.muted),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  onChanged: (v) => setState(() => _query = v),
                  style: T.sans(16),
                  decoration: InputDecoration(
                    border: InputBorder.none,
                    isCollapsed: true,
                    hintText: 'Search ${a.clauses.length} clauses',
                    hintStyle: T.sans(16, c: C.muted),
                  ),
                ),
              ),
            ]),
          ),
          if (counts.length > 1) ...[
            const SizedBox(height: 12),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(children: [
                _filterChip('All', a.clauses.length, null),
                for (final e in counts.entries) _filterChip(e.key == Risk.safe ? 'No risk' : e.key.label.replaceFirst(' risk', ''), e.value, e.key),
              ]),
            ),
          ],
          const SizedBox(height: 6),
          for (var gi = 0; gi < groups.length; gi++) ...[
            if (groups[gi].label != null) _groupHeader(groups[gi], first: gi == 0),
            for (final c in groups[gi].clauses) _clauseCard(a, c, groups[gi].label),
          ],
          if (groups.isEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 28),
              child: Center(child: Text('No clauses match.', style: T.sans(16, c: C.muted))),
            ),
        ])),
      ),
    ];
  }

  Widget _filterChip(String label, int count, Risk? risk) {
    final on = _riskFilter == risk;
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: Tap(
        onTap: () => setState(() => _riskFilter = risk),
        child: Container(
          padding: const EdgeInsets.fromLTRB(12, 8, 13, 8),
          decoration: BoxDecoration(
            color: on ? C.ink : Colors.white,
            borderRadius: BorderRadius.circular(20),
            border: Border.all(color: on ? C.ink : C.line),
          ),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            if (risk != null) ...[
              Container(width: 8, height: 8, decoration: BoxDecoration(color: risk.color, shape: BoxShape.circle)),
              const SizedBox(width: 7),
            ],
            Text(label, style: T.sans(14, w: FontWeight.w600, c: on ? Colors.white : C.ink)),
            const SizedBox(width: 6),
            Text('$count', style: T.sans(14, c: on ? Colors.white70 : C.muted)),
          ]),
        ),
      ),
    );
  }

  Widget _groupHeader(ClauseGroup g, {required bool first}) {
    final label = g.label!;
    final dot = label.indexOf(' · ');
    return Padding(
      padding: EdgeInsets.only(top: first ? 16 : 26, bottom: 10, left: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: dot < 0
                ? Text(label, style: T.label(s: 11.5))
                : Text.rich(
                    TextSpan(children: [
                      TextSpan(text: '${label.substring(0, dot)}   ', style: T.sans(15, w: FontWeight.w800, c: C.muted)),
                      TextSpan(text: label.substring(dot + 3), style: T.sans(15, w: FontWeight.w700)),
                    ]),
                  ),
          ),
          const SizedBox(width: 10),
          Text('${g.clauses.length}', style: T.sans(13.5, w: FontWeight.w600, c: C.faint)),
        ],
      ),
    );
  }

  Widget _clauseCard(Analysis a, Clause c, String? groupLabel) {
    final badge = badgeOf(c);
    final title = rowTitle(c, groupLabel);
    final summary = c.summary.trim();
    final accent = c.risk == Risk.high || c.risk == Risk.medium;
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Tap(
        onTap: () => _openClause(a, c.ref),
        child: Container(
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: C.line),
          ),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(13),
            child: IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // The risk shows as a coloured edge on high and medium clauses.
                  Container(width: 4, color: accent ? c.risk.color : Colors.transparent),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(12, 14, 14, 14),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Container(
                            width: 44,
                            height: 26,
                            padding: const EdgeInsets.symmetric(horizontal: 5),
                            alignment: Alignment.center,
                            decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(7)),
                            child: badge.isEmpty
                                ? const Icon(Icons.notes, size: 16, color: C.faint)
                                : Fit(Text(badge, maxLines: 1, style: T.sans(13.5, w: FontWeight.w800)), alignment: Alignment.center),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700, h: 1.25)),
                                if (summary.isNotEmpty && summary != title) ...[
                                  const SizedBox(height: 4),
                                  Text(summary, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(14, c: C.muted, h: 1.38)),
                                ],
                              ],
                            ),
                          ),
                          const SizedBox(width: 10),
                          Padding(
                            padding: const EdgeInsets.only(top: 5),
                            child: c.risk == Risk.none ? const SizedBox(width: 16) : RiskBars(c.risk),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _askBar() => Container(
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
        decoration: const BoxDecoration(color: Colors.white, border: Border(top: BorderSide(color: C.line))),
        child: Row(
          children: [
            Expanded(
              child: Tap(
                onTap: () => context.read<AppState>().openAsk(context, widget.doc),
                child: Container(
                  height: 56,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(12)),
                  child: Row(children: [
                    const Icon(Icons.speaker_notes_outlined, size: 22, color: C.muted),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text('Ask about this letter', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(17, c: C.muted)),
                    ),
                  ]),
                ),
              ),
            ),
            const SizedBox(width: 10),
            Tap(
              onTap: _voice,
              child: Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(12)),
                child: const Icon(Icons.mic_none, color: Colors.white, size: 26),
              ),
            ),
          ],
        ),
      );
}
