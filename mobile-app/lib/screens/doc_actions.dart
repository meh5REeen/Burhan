import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'analyzing.dart';
import 'results.dart';
import '../widgets/doc_row.dart';

void openDoc(BuildContext context, LegalDoc doc, {int tab = 0}) {
  final s = context.read<AppState>();
  switch (doc.status) {
    case DocStatus.ready:
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => ResultsScreen(doc: doc, initialTab: tab)));
    case DocStatus.analyzing:
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => AnalyzingScreen(doc: doc)));
    case DocStatus.failed:
      showAppDialog(
        context,
        icon: Icons.error_outline_rounded,
        title: "Couldn't read ${doc.title}",
        body: 'The text was too faint or the pages were cut off. Try analyzing it again.',
        action: 'Try again',
        onAction: () => s.retry(doc),
      );
  }
}

void showDocActions(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  showAppSheet<void>(
    context,
    builder: (ctx) {
      Widget row(IconData icon, String label, VoidCallback onTap, {Color color = C.ink, Color? tile}) => Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Tap(
              onTap: () {
                Navigator.pop(ctx);
                onTap();
              },
              child: Container(
                height: 58,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.md)),
                child: Row(children: [
                  IconTile(icon, bg: tile ?? C.brandSoft, color: color == C.ink ? C.brand : color, size: 36, iconSize: 20),
                  const SizedBox(width: 14),
                  Expanded(child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w600, c: color))),
                ]),
              ),
            ),
          );
      return Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            IconTile(docIcon(doc.kind), size: 48, iconSize: 24),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(doc.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sans(17, w: FontWeight.w700)),
                const SizedBox(height: 2),
                Text('${doc.subtitle} · ${doc.pages} pages · ${fmtDate(doc.date, year: true)}',
                    maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, c: C.muted)),
              ]),
            ),
          ]),
          const SizedBox(height: 18),
          row(Icons.description_rounded, 'Open', () => openDoc(context, doc)),
          row(Icons.chat_bubble_rounded, 'Ask about it', () {
            if (doc.status == DocStatus.ready) s.openAsk(context, doc);
          }),
          row(Icons.edit_rounded, 'Rename', () => _rename(context, doc)),
          row(Icons.delete_rounded, 'Delete', () => _confirmDelete(context, doc), color: C.red, tile: C.redTint),
        ],
      );
    },
  );
}

void _rename(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  final ctl = TextEditingController(text: doc.title);
  showDialog<void>(
    context: context,
    barrierColor: const Color(0x5C14181C),
    builder: (ctx) => Dialog(
      backgroundColor: C.paper,
      insetPadding: const EdgeInsets.symmetric(horizontal: 24, vertical: 24),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.sheet)),
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Rename document', style: T.sans(20, w: FontWeight.w700)),
            const SizedBox(height: 14),
            TextField(
              controller: ctl,
              autofocus: true,
              style: T.sans(16),
              decoration: InputDecoration(
                filled: true,
                fillColor: C.bg,
                contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(R.sm), borderSide: BorderSide.none),
                focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(R.sm), borderSide: const BorderSide(color: C.brand, width: 2)),
              ),
            ),
            const SizedBox(height: 18),
            BigButton('Save', onTap: () {
              final v = ctl.text.trim();
              Navigator.pop(ctx);
              if (v.isNotEmpty) s.rename(doc, v);
            }),
            const SizedBox(height: 4),
            Center(child: TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted)))),
          ],
        ),
      ),
    ),
  );
}

void _confirmDelete(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  showAppDialog(
    context,
    icon: Icons.delete_rounded,
    title: 'Delete ${doc.title}?',
    body: 'This removes the document and its analysis from your account. It cannot be undone.',
    action: 'Delete',
    danger: true,
    onAction: () => s.remove(doc),
  );
}
