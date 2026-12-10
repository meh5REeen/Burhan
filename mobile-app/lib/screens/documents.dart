import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../services/importer.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/folder_stack.dart';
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

    return SafeArea(
      bottom: false,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 14, 16, 0),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Flexible(child: Fit(Text('Documents', maxLines: 1, style: T.head(34)))),
                Tap(onTap: () => _addSheet(context), child: const Padding(padding: EdgeInsets.all(8), child: Icon(Icons.add, size: 32))),
              ],
            ),
          ),
          const SizedBox(height: 14),
          Padding(
            padding: const EdgeInsets.only(left: 24, right: 12),
            child: Row(
              children: [
                Expanded(
                  child: Container(
                    height: 52,
                    padding: const EdgeInsets.symmetric(horizontal: 14),
                    decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(12)),
                    child: Row(children: [
                      const Icon(Icons.search, size: 24, color: C.muted),
                      const SizedBox(width: 12),
                      Expanded(
                        child: TextField(
                          onChanged: (v) => setState(() => _query = v),
                          style: T.sans(17),
                          decoration: InputDecoration(
                            border: InputBorder.none,
                            isCollapsed: true,
                            hintText: 'Search documents',
                            hintStyle: T.sans(17, c: C.muted),
                          ),
                        ),
                      ),
                    ]),
                  ),
                ),
                PopupMenuButton<int>(
                  color: Colors.white,
                  icon: const Icon(Icons.keyboard_arrow_down, size: 28),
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
          const SizedBox(height: 14),
          // Wraps onto a second line on narrow phones so every filter is fully visible.
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 24),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _chip('All', count: s.docs.length),
                _chip('Attention', bars: true),
                _chip('Employment'),
                _chip('Agreements'),
              ],
            ),
          ),
          const SizedBox(height: 8),
          Expanded(
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 40),
              child: list.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.only(top: 60),
                      child: Center(child: Text('No documents match.', style: T.sans(16, c: C.muted))),
                    )
                  : FolderStack(
                      docs: list,
                      onTap: (d) => openDoc(context, d),
                      onLongPress: (d) => showDocActions(context, d),
                    ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _chip(String label, {int? count, bool bars = false}) {
    final on = _filter == label;
    return Tap(
      onTap: () => setState(() => _filter = label),
      child: Container(
        height: 44,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        alignment: Alignment.center,
        decoration: BoxDecoration(color: on ? C.ink : C.surface, borderRadius: BorderRadius.circular(11)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          if (bars) ...[const RiskBars(Risk.high, scale: 0.8), const SizedBox(width: 8)],
          Text(label, maxLines: 1, style: T.sans(15.5, w: on ? FontWeight.w700 : FontWeight.w500, c: on ? Colors.white : C.ink)),
          if (count != null) Text(' $count', style: T.sans(15.5, c: on ? Colors.white70 : C.muted)),
        ]),
      ),
    );
  }

  Widget _empty(BuildContext context, AppState s) => SafeArea(
        bottom: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(24, 14, 24, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Documents', style: T.head(34)),
              const SizedBox(height: 70),
              Padding(
                padding: const EdgeInsets.only(left: 18),
                child: DashedBox(radius: 6, width: 90, height: 24),
              ),
              DashedBox(
                radius: 16,
                minHeight: 213,
                width: double.infinity,
                padding: const EdgeInsets.fromLTRB(24, 22, 24, 20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Nothing filed yet', style: T.head(29)),
                    const SizedBox(height: 14),
                    Text(
                      'Add a letter or agreement you’ve been asked to sign. It will be kept here, read and explained.',
                      style: T.sans(17, c: C.muted, h: 1.4),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 28),
              Row(children: [
                Expanded(flex: 8, child: _emptyAction(Icons.crop_free, 'Scan', true, () => openScanner(context), scan: true)),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _emptyAction(Icons.file_upload_outlined, 'File', false, () => pickFile(context))),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _emptyAction(Icons.image_outlined, 'Photos', false, () => pickPhotos(context))),
              ]),
              const SizedBox(height: 28),
            ],
          ),
        ),
      );

  Widget _emptyAction(IconData icon, String label, bool primary, VoidCallback onTap, {bool scan = false}) => Tap(
        onTap: onTap,
        child: actionTile(icon, label, primary, scan: scan),
      );

  void _addSheet(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(24))),
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 24, 24, 20),
          child: Row(children: [
            Expanded(
                flex: 8,
                child: _emptyAction(Icons.crop_free, 'Scan', true, () {
                  Navigator.pop(ctx);
                  openScanner(context);
                }, scan: true)),
            const SizedBox(width: 10),
            Expanded(
                flex: 5,
                child: _emptyAction(Icons.file_upload_outlined, 'File', false, () {
                  Navigator.pop(ctx);
                  pickFile(context);
                })),
            const SizedBox(width: 10),
            Expanded(
                flex: 5,
                child: _emptyAction(Icons.image_outlined, 'Photos', false, () {
                  Navigator.pop(ctx);
                  pickPhotos(context);
                })),
          ]),
        ),
      ),
    );
  }
}
