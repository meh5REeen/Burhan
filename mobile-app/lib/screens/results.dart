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
                  title: doc.title,
                  trailing: [
                    TopIcon(_speaking ? Icons.volume_off_rounded : Icons.volume_up_rounded, onTap: a == null ? null : () => _speak(a)),
                    PopupMenuButton<String>(
                      color: C.paper,
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.md)),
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
                      child: Padding(
                        padding: const EdgeInsets.all(6),
                        child: Container(
                          width: 44,
                          height: 44,
                          decoration: const BoxDecoration(color: C.paper, shape: BoxShape.circle),
                          child: const Icon(Icons.more_horiz_rounded, size: 22),
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                  ],
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 4, 20, 0),
                  child: SegBar(
                    items: const ['Overview', 'Clauses', 'Risks', 'Original'],
                    index: _tab,
                    onChanged: (i) {
                      if (i == 3) {
                        Navigator.of(context).push(MaterialPageRoute(builder: (_) => OriginalViewerScreen(doc: widget.doc)));
                      } else {
                        setState(() => _tab = i);
                      }
                    },
                  ),
                ),
                Expanded(
                  child: CustomScrollView(
                    slivers: [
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
                                : const CircularProgressIndicator(color: C.brand),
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

  // ---------------------------------------------------------------- overview

  (IconData, String) _riskLook(Finding f) {
    if (f.missing) return (Icons.help_outline_rounded, 'Missing');
    return switch (f.risk) {
      Risk.high => (Icons.gavel_rounded, 'High risk'),
      Risk.medium => (Icons.help_rounded, 'Unclear'),
      _ => (Icons.info_rounded, 'Worth knowing'),
    };
  }

  Widget _tile(Analysis a, Finding f, {required bool wide}) {
    final (icon, label) = _riskLook(f);
    final high = !f.missing && f.risk == Risk.high;
    final tone = f.missing ? C.muted : f.risk.color;
    final soft = f.missing ? C.surface : f.risk.tint;
    return Tap(
      onTap: f.ref == null ? null : () => _openClause(a, f.ref!),
      child: Container(
        width: double.infinity,
        constraints: BoxConstraints(minHeight: wide ? 0 : 124),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: high ? C.redTint : C.paper, borderRadius: BorderRadius.circular(R.md)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            IconTile(icon, bg: high ? C.paper : soft, color: tone, size: 34, iconSize: 19),
            const SizedBox(height: 10),
            Text(label, style: T.label(c: high ? C.redInk : C.muted)),
            const SizedBox(height: 2),
            Text(f.title, maxLines: 3, overflow: TextOverflow.ellipsis, style: T.sans(15, w: FontWeight.w700, h: 1.25)),
            if (f.detail.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(f.detail, maxLines: wide ? 3 : 2, overflow: TextOverflow.ellipsis, style: T.sans(13, c: high ? const Color(0xFF6E2A1F) : C.muted, h: 1.4)),
            ],
          ],
        ),
      ),
    );
  }

  Widget _bento(Analysis a) {
    final shown = a.findings.take(6).toList();
    // High-risk findings get a full-width tile; the rest sit two to a row.
    final rows = <Widget>[];
    final pending = <Finding>[];
    void flush() {
      for (var i = 0; i < pending.length; i += 2) {
        rows.add(Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(child: _tile(a, pending[i], wide: false)),
            const SizedBox(width: 10),
            Expanded(child: i + 1 < pending.length ? _tile(a, pending[i + 1], wide: false) : const SizedBox.shrink()),
          ],
        ));
      }
      pending.clear();
    }

    for (final f in shown) {
      if (!f.missing && f.risk == Risk.high) {
        flush();
        rows.add(_tile(a, f, wide: true));
      } else {
        pending.add(f);
      }
    }
    flush();
    return Column(children: [
      for (var i = 0; i < rows.length; i++) Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 10), child: rows[i]),
    ]);
  }

  List<Widget> _overview(Analysis a) {
    final score = a.healthScore;
    final (band, bandColor) = a.healthBand;
    final high = a.clauses.where((c) => c.risk == Risk.high).length;
    final medium = a.clauses.where((c) => c.risk == Risk.medium).length;
    final fine = a.clauses.length - high - medium;
    final att = a.attention;
    return [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
        sliver: SliverToBoxAdapter(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              AppCard(
                child: Row(
                  children: [
                    ProgressRing(
                      value: score / 100,
                      size: 96,
                      stroke: 10,
                      color: bandColor,
                      track: const Color(0xFFF1EEE8),
                      child: Column(mainAxisSize: MainAxisSize.min, children: [
                        Text('$score', style: T.sans(28, w: FontWeight.w800, ls: -1, h: 1)),
                        Text('of 100', style: T.sans(10.5, w: FontWeight.w600, c: C.muted)),
                      ]),
                    ),
                    const SizedBox(width: 16),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Contract health', style: T.label()),
                          const SizedBox(height: 2),
                          Text(att > 0 ? '$band — check $att ${att == 1 ? 'clause' : 'clauses'}' : '$band — nothing to flag',
                              style: T.sans(18, w: FontWeight.w700, ls: -0.3, h: 1.25)),
                          const SizedBox(height: 8),
                          Wrap(spacing: 6, runSpacing: 6, children: [
                            if (high > 0) StatusChip('$high high', color: C.red, bg: C.redTint),
                            if (medium > 0) StatusChip('$medium unclear', color: C.amber, bg: C.amberTint),
                            if (fine > 0) StatusChip('$fine fine', color: C.safe, bg: C.greenTint),
                          ]),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              if (a.findings.isNotEmpty) ...[
                const SizedBox(height: 10),
                _bento(a),
                if (a.findings.length > 6) ...[
                  const SizedBox(height: 12),
                  Center(child: ULink('See all ${a.findings.length} risks', onTap: () => setState(() => _tab = 2))),
                ],
              ],
              if (a.missingTitle.isNotEmpty) ...[
                const SizedBox(height: 10),
                AppCard(
                  radius: R.md,
                  padding: const EdgeInsets.all(14),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const IconTile(Icons.help_outline_rounded, bg: C.surface, color: C.muted, size: 34, iconSize: 19),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Missing', style: T.label()),
                            const SizedBox(height: 2),
                            Text(a.missingTitle, style: T.sans(15, w: FontWeight.w700, h: 1.25)),
                            if (a.missingNote.isNotEmpty) ...[
                              const SizedBox(height: 2),
                              Text(a.missingNote, style: T.sans(13, c: C.muted, h: 1.4)),
                            ],
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 10),
              AppCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('In short', style: T.label()),
                    const SizedBox(height: 6),
                    Text(a.summary, style: T.sans(15, h: 1.5)),
                    const SizedBox(height: 14),
                    Row(
                      children: [
                        Text('Confidence', style: T.sans(13, c: C.muted)),
                        const Spacer(),
                        Container(
                          width: 90,
                          height: 6,
                          alignment: Alignment.centerLeft,
                          decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(999)),
                          child: FractionallySizedBox(
                            widthFactor: a.confidence.clamp(0.0, 1.0).toDouble(),
                            child: Container(decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(999))),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Text('${(a.confidence * 100).round()}%', style: T.sans(13, w: FontWeight.w700)),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    ];
  }

  // ------------------------------------------------------------------- risks

  List<Widget> _risks(Analysis a) {
    return [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
        sliver: SliverList(
          delegate: SliverChildListDelegate([
            if (a.findings.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 40),
                child: Center(child: Text('Nothing to flag in this document.', style: T.sans(16, c: C.muted))),
              ),
            for (final f in a.findings)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: f.missing ? _missingCard(f) : _riskCard(a, f),
              ),
          ]),
        ),
      ),
    ];
  }

  Widget _missingCard(Finding f) => Container(
        width: double.infinity,
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(borderRadius: BorderRadius.circular(R.lg), border: Border.all(color: const Color(0xFFD8D5CE), width: 1.5)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const StatusChip('Missing', icon: Icons.add_circle_outline_rounded),
            const SizedBox(height: 10),
            Text(f.title, style: T.sans(16, w: FontWeight.w700, h: 1.3)),
            if (f.detail.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(f.detail, style: T.sans(13.5, c: C.muted, h: 1.45)),
            ],
          ],
        ),
      );

  Widget _riskCard(Analysis a, Finding f) {
    final high = f.risk == Risk.high;
    return Tap(
      onTap: f.ref == null ? null : () => _openClause(a, f.ref!),
      child: AppCard(
        color: high ? C.redTint : C.paper,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                high
                    ? const StatusChip('High risk', icon: Icons.priority_high_rounded, color: C.red, bg: C.paper)
                    : StatusChip.risk(f.risk),
                if (f.ref != null) Text('Clause ${a.numberOf(f.ref!)}', style: T.sans(13, w: FontWeight.w700, c: high ? C.redInk : C.muted)),
              ],
            ),
            const SizedBox(height: 10),
            Text(f.title, style: T.sans(17, w: FontWeight.w700, h: 1.25)),
            const SizedBox(height: 4),
            Text(f.detail, style: T.sans(13.5, c: high ? const Color(0xFF6E2A1F) : C.muted, h: 1.45)),
            if (f.ref != null) ...[
              const SizedBox(height: 10),
              Text('See what to ask →', style: T.sans(14, w: FontWeight.w700, c: high ? C.red : C.brand)),
            ],
          ],
        ),
      ),
    );
  }

  // ----------------------------------------------------------------- clauses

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
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
        sliver: SliverList(
            delegate: SliverChildListDelegate([
          Container(
            height: 50,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(999)),
            child: Row(children: [
              const Icon(Icons.search_rounded, size: 22, color: C.faint),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  onChanged: (v) => setState(() => _query = v),
                  cursorColor: C.brand,
                  style: T.sans(15),
                  decoration: InputDecoration(
                    border: InputBorder.none,
                    isCollapsed: true,
                    hintText: 'Search ${a.clauses.length} clauses',
                    hintStyle: T.sans(15, c: C.faint),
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
          height: 38,
          padding: const EdgeInsets.symmetric(horizontal: 14),
          decoration: BoxDecoration(color: on ? C.ink : C.paper, borderRadius: BorderRadius.circular(999)),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            if (risk != null) ...[
              Container(width: 8, height: 8, decoration: BoxDecoration(color: risk.color, shape: BoxShape.circle)),
              const SizedBox(width: 7),
            ],
            Text(label, style: T.sans(13.5, w: FontWeight.w600, c: on ? Colors.white : C.ink)),
            const SizedBox(width: 6),
            Text('$count', style: T.sans(13.5, c: on ? Colors.white60 : C.faint)),
          ]),
        ),
      ),
    );
  }

  Widget _groupHeader(ClauseGroup g, {required bool first}) {
    final label = g.label!;
    final dot = label.indexOf(' · ');
    return Padding(
      padding: EdgeInsets.only(top: first ? 16 : 22, bottom: 8, left: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: dot < 0
                ? Text(label, style: T.label())
                : Text.rich(
                    TextSpan(children: [
                      TextSpan(text: '${label.substring(0, dot)}   ', style: T.sans(13, w: FontWeight.w800, c: C.muted)),
                      TextSpan(text: label.substring(dot + 3), style: T.sans(13, w: FontWeight.w700)),
                    ]),
                  ),
          ),
          const SizedBox(width: 10),
          Text('${g.clauses.length}', style: T.sans(13, w: FontWeight.w600, c: C.faint)),
        ],
      ),
    );
  }

  Widget _clauseCard(Analysis a, Clause c, String? groupLabel) {
    final badge = badgeOf(c);
    final title = rowTitle(c, groupLabel);
    final summary = c.summary.trim();
    final edge = switch (c.risk) {
      Risk.high => const Color(0xFFF2C2B8),
      Risk.medium => const Color(0xFFEBD3A8),
      _ => null,
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Tap(
        onTap: () => _openClause(a, c.ref),
        child: Container(
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
          decoration: BoxDecoration(
            color: C.paper,
            borderRadius: BorderRadius.circular(R.md),
            border: edge == null ? null : Border.all(color: edge, width: 1.5),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 42,
                height: 28,
                padding: const EdgeInsets.symmetric(horizontal: 5),
                alignment: Alignment.center,
                decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(9)),
                child: badge.isEmpty
                    ? const Icon(Icons.notes_rounded, size: 16, color: C.faint)
                    : Fit(Text(badge, maxLines: 1, style: T.sans(13, w: FontWeight.w800)), alignment: Alignment.center),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(15, w: FontWeight.w700, h: 1.25)),
                    if (summary.isNotEmpty && summary != title) ...[
                      const SizedBox(height: 3),
                      Text(summary, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(13, c: C.muted, h: 1.4)),
                    ],
                  ],
                ),
              ),
              const SizedBox(width: 10),
              switch (c.risk) {
                Risk.high => const StatusChip('High', color: C.red, bg: C.redTint),
                Risk.medium => const StatusChip('Unclear', color: C.amber, bg: C.amberTint),
                Risk.low || Risk.safe => const Padding(padding: EdgeInsets.only(top: 2), child: Icon(Icons.check_circle_rounded, size: 20, color: C.safe)),
                Risk.none => const SizedBox(width: 4),
              },
            ],
          ),
        ),
      ),
    );
  }

  // --------------------------------------------------------------------- ask

  Widget _askBar() => Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 14),
        child: Row(
          children: [
            Expanded(
              child: Tap(
                onTap: () => context.read<AppState>().openAsk(context, widget.doc),
                child: Container(
                  height: 52,
                  padding: const EdgeInsets.symmetric(horizontal: 18),
                  decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(999), boxShadow: Shadows.soft),
                  child: Row(children: [
                    Expanded(
                      child: Text('Ask about this letter', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(15, c: C.faint)),
                    ),
                  ]),
                ),
              ),
            ),
            const SizedBox(width: 10),
            Tap(
              onTap: _voice,
              child: Container(
                width: 52,
                height: 52,
                decoration: const BoxDecoration(color: C.brand, shape: BoxShape.circle),
                child: const Icon(Icons.mic_rounded, color: Colors.white, size: 24),
              ),
            ),
          ],
        ),
      );
}
