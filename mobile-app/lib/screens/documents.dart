import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../services/importer.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/doc_row.dart';
import 'doc_actions.dart';

class DocumentsScreen extends StatefulWidget {
  const DocumentsScreen({super.key});
  @override
  State<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends State<DocumentsScreen> {
  String _filter = 'All';
  String _query = '';
  int _sort = 0;

  bool _match(LegalDoc d) {
    switch (_filter) {
      case 'Attention':
        if (!(d.status == DocStatus.failed || d.risk == Risk.high || d.risk == Risk.medium)) return false;
      case 'Employment':
        if (d.kind != DocKind.employment) return false;
      case 'Agreements':
        if (d.kind == DocKind.employment || d.kind == DocKind.other) return false;
    }
    if (_query.isEmpty) return true;
    final q = _query.toLowerCase();
    return d.title.toLowerCase().contains(q) || d.subtitle.toLowerCase().contains(q);
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    var list = s.docs.where(_match).toList();
    if (_sort == 1) list = list.reversed.toList();
    if (_sort == 2) list.sort((a, b) => a.title.toLowerCase().compareTo(b.title.toLowerCase()));

    if (s.docs.isEmpty) return _empty(context, s);

    // Under "Newest first" and "Oldest first" the list is split into This week and Earlier.
    final grouped = _sort != 2;
    final weekAgo = DateTime.now().subtract(const Duration(days: 7));
    final recent = grouped ? list.where((d) => d.date.isAfter(weekAgo)).toList() : <LegalDoc>[];
    final older = grouped ? list.where((d) => !d.date.isAfter(weekAgo)).toList() : list;

    Widget row(LegalDoc d) => DocRow(d, showDate: true, onTap: () => openDoc(context, d), onLongPress: () => showDocActions(context, d));
    Widget heading(String t) => Padding(padding: const EdgeInsets.fromLTRB(4, 8, 0, 10), child: Text(t, style: T.label()));

    return SafeArea(
      bottom: false,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Flexible(child: Fit(Text('Documents', maxLines: 1, style: T.head(28)))),
                Tap(
                  onTap: () => _addSheet(context),
                  child: Container(
                    width: 44,
                    height: 44,
                    decoration: const BoxDecoration(color: C.brand, shape: BoxShape.circle),
                    child: const Icon(Icons.add_rounded, size: 24, color: Colors.white),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          Padding(
            padding: const EdgeInsets.only(left: 20, right: 12),
            child: Row(
              children: [
                Expanded(
                  child: Container(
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
                            hintText: 'Search documents',
                            hintStyle: T.sans(15, c: C.faint),
                          ),
                        ),
                      ),
                    ]),
                  ),
                ),
                PopupMenuButton<int>(
                  color: C.paper,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.md)),
                  icon: const Icon(Icons.swap_vert_rounded, size: 24, color: C.muted),
                  onSelected: (v) => setState(() => _sort = v),
                  itemBuilder: (_) => [
                    for (final e in const ['Newest first', 'Oldest first', 'A to Z'].asMap().entries)
                      PopupMenuItem(
                          value: e.key, child: Text(e.value, style: T.sans(15, w: _sort == e.key ? FontWeight.w700 : FontWeight.w400))),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Wraps onto a second line on narrow phones so every filter is fully visible.
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _chip('All', count: s.docs.length),
                _chip('Attention', dot: C.red),
                _chip('Employment'),
                _chip('Agreements'),
              ],
            ),
          ),
          const SizedBox(height: 8),
          Expanded(
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
              child: list.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.only(top: 60),
                      child: Center(child: Text('No documents match.', style: T.sans(16, c: C.muted))),
                    )
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (recent.isNotEmpty) ...[heading('This week'), for (final d in recent) row(d)],
                        if (older.isNotEmpty) ...[
                          if (grouped) heading('Earlier'),
                          for (final d in older) row(d),
                        ],
                      ],
                    ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _chip(String label, {int? count, Color? dot}) {
    final on = _filter == label;
    return Tap(
      onTap: () => setState(() => _filter = label),
      child: Container(
        height: 40,
        padding: const EdgeInsets.symmetric(horizontal: 14),
        alignment: Alignment.center,
        decoration: BoxDecoration(color: on ? C.ink : C.paper, borderRadius: BorderRadius.circular(999)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          if (dot != null) ...[Container(width: 8, height: 8, decoration: BoxDecoration(color: dot, shape: BoxShape.circle)), const SizedBox(width: 7)],
          Text(label, maxLines: 1, style: T.sans(13.5, w: FontWeight.w600, c: on ? Colors.white : C.ink)),
          if (count != null) Text(' $count', style: T.sans(13.5, c: on ? Colors.white60 : C.faint)),
        ]),
      ),
    );
  }

  Widget _empty(BuildContext context, AppState s) => SafeArea(
        bottom: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Documents', style: T.head(28)),
              const SizedBox(height: 36),
              AppCard(
                padding: const EdgeInsets.fromLTRB(22, 28, 22, 22),
                child: Column(
                  children: [
                    const IconTile(Icons.folder_open_rounded, size: 64, iconSize: 30),
                    const SizedBox(height: 16),
                    Text('Nothing here yet', textAlign: TextAlign.center, style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
                    const SizedBox(height: 6),
                    Text(
                      'Add a letter or agreement you’ve been asked to sign. BURHAN will read it and explain it.',
                      textAlign: TextAlign.center,
                      style: T.sans(15, c: C.muted, h: 1.45),
                    ),
                    const SizedBox(height: 20),
                    BigButton('Scan a document', icon: Icons.document_scanner_rounded, onTap: () => openScanner(context)),
                    const SizedBox(height: 14),
                    Wrap(alignment: WrapAlignment.center, spacing: 18, runSpacing: 6, children: [
                      ULink('Upload a file', onTap: () => pickFile(context)),
                      ULink('Choose photos', onTap: () => pickPhotos(context)),
                    ]),
                  ],
                ),
              ),
            ],
          ),
        ),
      );

  void _addSheet(BuildContext context) {
    Widget option(BuildContext ctx, IconData icon, String title, String sub, VoidCallback go, {bool primary = false}) => Tap(
          onTap: () {
            Navigator.pop(ctx);
            go();
          },
          child: Container(
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(color: primary ? C.brand : C.paper, borderRadius: BorderRadius.circular(R.lg)),
            child: Row(children: [
              Icon(icon, size: 24, color: primary ? Colors.white : C.ink),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(title, style: T.sans(15, w: FontWeight.w700, c: primary ? Colors.white : C.ink)),
                  Text(sub, style: T.sans(13, c: primary ? Colors.white.withOpacity(0.75) : C.muted)),
                ]),
              ),
              Icon(Icons.chevron_right_rounded, color: primary ? Colors.white : C.faint),
            ]),
          ),
        );

    showAppSheet<void>(
      context,
      builder: (ctx) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Add a document', style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
          const SizedBox(height: 2),
          Text('You’ll check the pages before anything is analysed.', style: T.sans(13, c: C.muted)),
          const SizedBox(height: 16),
          option(ctx, Icons.document_scanner_rounded, 'Scan with camera', 'Best for paper', () => openScanner(context), primary: true),
          option(ctx, Icons.upload_file_rounded, 'Upload a file', 'PDF or Word, up to 25 MB', () => pickFile(context)),
          option(ctx, Icons.image_rounded, 'Choose photos', 'Pick pages in order', () => pickPhotos(context)),
        ],
      ),
    );
  }
}
