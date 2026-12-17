import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../data/api_repository.dart' show ApiException;
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/doc_row.dart';
import 'voice.dart';

class AskScreen extends StatefulWidget {
  const AskScreen({super.key});
  @override
  State<AskScreen> createState() => _AskScreenState();
}

class _AskScreenState extends State<AskScreen> {
  final Map<String, List<ChatMsg>> _chats = {};
  final TextEditingController _input = TextEditingController();
  final ScrollController _scroll = ScrollController();
  bool _busy = false;

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  LegalDoc? _current(AppState s) {
    final d = s.askDoc;
    if (d != null) return s.byId(d.id);
    final ready = s.readyDocs;
    return ready.isEmpty ? null : ready.first;
  }

  Future<void> _send(String text, LegalDoc doc) async {
    final q = text.trim();
    if (q.isEmpty || _busy) return;
    final repo = context.read<AppState>().repo;
    final list = _chats.putIfAbsent(doc.id, () => []);
    setState(() {
      list.add(ChatMsg.user(q));
      _busy = true;
      _input.clear();
    });
    _toEnd();
    AskAnswer a;
    try {
      a = await repo.ask(doc.id, q);
    } on ApiException catch (e) {
      a = AskAnswer(headline: 'Could not answer', body: e.message, citations: const []);
    } catch (_) {
      a = const AskAnswer(headline: 'Could not answer', body: 'Something went wrong. Please try again.', citations: []);
    }
    if (!mounted) return;
    setState(() {
      list.add(ChatMsg.bot(a));
      _busy = false;
    });
    _toEnd();
  }

  void _toEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(_scroll.position.maxScrollExtent + 200, duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      }
    });
  }

  Future<void> _voice(LegalDoc doc) async {
    final text = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => VoiceScreen(context: doc.title.toUpperCase())),
    );
    if (text != null && mounted) _send(text, doc);
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    final doc = _current(s);
    final pending = s.takePending();
    if (pending != null && doc != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _send(pending, doc));
    }
    final msgs = doc == null ? <ChatMsg>[] : (_chats[doc.id] ?? const <ChatMsg>[]);

    return SafeArea(
      bottom: false,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
            child: Text('Ask', style: T.head(28)),
          ),
          if (doc != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
              child: _docPicker(s, doc),
            ),
          Expanded(
            child: doc == null
                ? Center(child: Text('Add a document to ask about it.', style: T.sans(16, c: C.muted)))
                : ListView(
                    controller: _scroll,
                    padding: const EdgeInsets.fromLTRB(20, 18, 20, 20),
                    children: [
                      if (msgs.isEmpty) ...[
                        Padding(padding: const EdgeInsets.only(left: 4, bottom: 10), child: Text('Try asking', style: T.label())),
                        _suggestionCards(const ['Can they keep my whole deposit if I leave early?', 'What counts as a breach?', 'Explain the notice period'], doc),
                      ],
                      for (var i = 0; i < msgs.length; i++) _msg(msgs[i], doc, i == msgs.length - 1),
                      if (_busy)
                        Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: Row(children: [
                            const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: C.brand)),
                            const SizedBox(width: 10),
                            Expanded(child: Text('Reading the letter…', style: T.sans(14, c: C.muted))),
                          ]),
                        ),
                    ],
                  ),
          ),
          if (doc != null) _inputBar(doc),
        ],
      ),
    );
  }

  /// "13 Dec, 14:27 · 1 page": tells apart documents that have the same title.
  String _when(LegalDoc d) {
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    final t = d.date.toLocal();
    final hh = t.hour.toString().padLeft(2, '0'), mm = t.minute.toString().padLeft(2, '0');
    return '${t.day} ${months[t.month - 1]}, $hh:$mm · ${d.pages} ${d.pages == 1 ? 'page' : 'pages'}';
  }

  /// "Asking about  Employment Letter ⌄": the document the questions are about.
  Widget _docPicker(AppState s, LegalDoc doc) {
    final ready = s.readyDocs;
    return PopupMenuButton<LegalDoc>(
      color: C.paper,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.md)),
      onSelected: s.setAskDoc,
      itemBuilder: (_) => [
        for (final d in ready)
          PopupMenuItem(
            value: d,
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Text(d.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(15, w: FontWeight.w600)),
              Text(_when(d), style: T.sans(12, c: C.muted)),
            ]),
          ),
      ],
      child: Container(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.lg)),
        child: Row(children: [
          IconTile(docIcon(doc.kind), bg: doc.risk.tint, color: doc.risk == Risk.none ? C.muted : doc.risk.color, size: 36, iconSize: 19),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Asking about', style: T.sans(12, c: C.muted)),
              Text(doc.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(15, w: FontWeight.w700)),
            ]),
          ),
          const Icon(Icons.expand_more_rounded, color: C.muted),
        ]),
      ),
    );
  }

  /// First-time suggestions: one white row per question.
  Widget _suggestionCards(List<String> items, LegalDoc doc) => Column(
        children: [
          for (final t in items)
            Tap(
              onTap: () => _send(t, doc),
              child: Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.md)),
                child: Row(children: [
                  Expanded(child: Text(t, style: T.sans(15, h: 1.35))),
                  const SizedBox(width: 10),
                  const Icon(Icons.north_east_rounded, size: 20, color: C.brand),
                ]),
              ),
            ),
        ],
      );

  /// Follow-up questions after an answer: a row of pills.
  Widget _suggestions(List<String> items, LegalDoc doc) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: [
            for (final t in items)
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: Tap(
                  onTap: () => _send(t, doc),
                  child: Container(
                    constraints: const BoxConstraints(maxWidth: 260),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                    decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(999)),
                    child: Text(t, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13.5, w: FontWeight.w600)),
                  ),
                ),
              ),
          ],
        ),
      );

  Widget _msg(ChatMsg m, LegalDoc doc, bool last) {
    if (m.isUser) {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          constraints: const BoxConstraints(maxWidth: 280),
          margin: const EdgeInsets.only(bottom: 14, left: 24),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: const BoxDecoration(
            color: C.brand,
            borderRadius: BorderRadius.only(
              topLeft: Radius.circular(20),
              topRight: Radius.circular(20),
              bottomLeft: Radius.circular(20),
              bottomRight: Radius.circular(6),
            ),
          ),
          child: Text(m.text, style: T.sans(15, c: Colors.white, h: 1.4)),
        ),
      );
    }
    final a = m.answer!;
    return Padding(
      padding: const EdgeInsets.only(bottom: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(a.headline, style: T.sans(20, w: FontWeight.w700, ls: -0.3, h: 1.25)),
                const SizedBox(height: 6),
                Text.rich(TextSpan(style: T.sans(15, h: 1.5), children: [
                  TextSpan(text: a.body),
                  for (var i = 0; i < a.citations.length; i++)
                    WidgetSpan(
                      alignment: PlaceholderAlignment.top,
                      child: Text('${i + 1}', style: T.sans(10, w: FontWeight.w800, c: C.brand)),
                    ),
                ])),
                if (a.quote != null) ...[
                  const SizedBox(height: 12),
                  if ((a.quoteRef ?? '').isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(a.quoteRef!, style: T.label())),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
                    decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(14)),
                    child: Text(a.quote!, style: T.serif(13.5, h: 1.6)),
                  ),
                ],
                if (a.citations.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (var i = 0; i < a.citations.length; i++)
                        Container(
                          padding: const EdgeInsets.fromLTRB(7, 6, 12, 6),
                          decoration: BoxDecoration(color: a.citations[i].verified ? C.greenTint : C.surface, borderRadius: BorderRadius.circular(999)),
                          child: Row(mainAxisSize: MainAxisSize.min, children: [
                            Container(
                              width: 20,
                              height: 20,
                              alignment: Alignment.center,
                              decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(6)),
                              child: Text('${i + 1}', style: T.sans(11, w: FontWeight.w700, c: Colors.white)),
                            ),
                            const SizedBox(width: 8),
                            Flexible(
                              child: Text(a.citations[i].label,
                                  style: T.sans(13, w: FontWeight.w700, c: a.citations[i].verified ? C.green : C.ink)),
                            ),
                            if (a.citations[i].verified) ...[
                              const SizedBox(width: 6),
                              const Icon(Icons.verified_rounded, size: 16, color: C.green),
                            ],
                          ]),
                        ),
                    ],
                  ),
                ],
              ],
            ),
          ),
          if (last && a.followUps.isNotEmpty) ...[
            const SizedBox(height: 12),
            _suggestions(a.followUps, doc),
          ],
        ],
      ),
    );
  }

  Widget _inputBar(LegalDoc doc) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 14),
        child: ValueListenableBuilder<TextEditingValue>(
          valueListenable: _input,
          builder: (_, v, __) {
            final has = v.text.trim().isNotEmpty;
            return Row(
              children: [
                Expanded(
                  child: Container(
                    height: 52,
                    padding: const EdgeInsets.symmetric(horizontal: 18),
                    decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(999), boxShadow: Shadows.soft),
                    alignment: Alignment.center,
                    child: TextField(
                      controller: _input,
                      onSubmitted: (t) => _send(t, doc),
                      textInputAction: TextInputAction.send,
                      cursorColor: C.brand,
                      style: T.sans(15),
                      decoration: InputDecoration(
                        border: InputBorder.none,
                        isCollapsed: true,
                        hintText: 'Ask in English or Urdu',
                        hintStyle: T.sans(15, c: C.faint),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Tap(
                  onTap: () => has ? _send(_input.text, doc) : _voice(doc),
                  child: Container(
                    width: 52,
                    height: 52,
                    decoration: const BoxDecoration(color: C.brand, shape: BoxShape.circle),
                    child: Icon(has ? Icons.arrow_upward_rounded : Icons.mic_rounded, color: Colors.white, size: 24),
                  ),
                ),
              ],
            );
          },
        ),
      );
}
