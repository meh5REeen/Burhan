import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'analyzing.dart';
import 'results.dart';

void openDoc(BuildContext context, LegalDoc doc, {int tab = 0}) {
  final s = context.read<AppState>();
  switch (doc.status) {
    case DocStatus.ready:
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => ResultsScreen(doc: doc, initialTab: tab)));
    case DocStatus.analyzing:
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => AnalyzingScreen(doc: doc)));
    case DocStatus.failed:
      showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          backgroundColor: Colors.white,
          title: Text('Could not read this document', style: T.sans(18, w: FontWeight.w700)),
          content: Text('Try analyzing ${doc.title} again.', style: T.sans(15, c: C.muted)),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted))),
            TextButton(
              onPressed: () {
                Navigator.pop(ctx);
                s.retry(doc);
              },
              child: Text('Try again', style: T.sans(15, w: FontWeight.w700)),
            ),
          ],
        ),
      );
  }
}

void showDocActions(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  showModalBottomSheet<void>(
    context: context,
    backgroundColor: Colors.transparent,
    barrierColor: Colors.black.withOpacity(0.32),
    // Without this the sheet is capped at 9/16 of the screen and the Delete row was cut off.
    isScrollControlled: true,
    builder: (ctx) {
      Widget row(IconData icon, String label, VoidCallback onTap, {Color color = C.ink}) => Tap(
            onTap: () {
              Navigator.pop(ctx);
              onTap();
            },
            child: SizedBox(
              height: 56,
              child: Row(children: [
                Icon(icon, size: 26, color: color),
                const SizedBox(width: 20),
                Expanded(
                    child: Text(label,
                        maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(20, w: FontWeight.w600, c: color, ls: -0.3))),
              ]),
            ),
          );
      return SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(padding: const EdgeInsets.only(left: 16), child: Tag(doc.kind.tag, color: doc.kind.tint)),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(24, 22, 24, 32),
              decoration: BoxDecoration(
                color: doc.kind.tint,
                borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
              ),
              child: SafeArea(
                top: false,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(doc.title, style: T.head(30)),
                    const SizedBox(height: 8),
                    Row(children: [
                      if (doc.status == DocStatus.ready) ...[RiskBars(doc.risk, scale: 0.9), const SizedBox(width: 10)],
                      Flexible(
                        child: Text(
                          '${doc.subtitle} · ${doc.pages} pages · ${fmtDate(doc.date, year: true)}',
                          style: T.sans(15, c: C.muted),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ]),
                    const SizedBox(height: 22),
                    row(Icons.description_outlined, 'Open', () => openDoc(context, doc)),
                    row(Icons.speaker_notes_outlined, 'Ask about it', () {
                      if (doc.status == DocStatus.ready) s.openAsk(context, doc);
                    }),
                    row(Icons.edit_outlined, 'Rename', () => _rename(context, doc)),
                    row(Icons.delete_outline, 'Delete', () => _confirmDelete(context, doc), color: C.red),
                  ],
                ),
              ),
            ),
          ],
        ),
      );
    },
  );
}

void _rename(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  final ctl = TextEditingController(text: doc.title);
  showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      backgroundColor: Colors.white,
      title: Text('Rename', style: T.sans(18, w: FontWeight.w700)),
      content: TextField(controller: ctl, autofocus: true, style: T.sans(17)),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted))),
        TextButton(
          onPressed: () {
            final v = ctl.text.trim();
            Navigator.pop(ctx);
            if (v.isNotEmpty) s.rename(doc, v);
          },
          child: Text('Save', style: T.sans(15, w: FontWeight.w700)),
        ),
      ],
    ),
  );
}

void _confirmDelete(BuildContext context, LegalDoc doc) {
  final s = context.read<AppState>();
  showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      backgroundColor: Colors.white,
      title: Text('Delete ${doc.title}?', style: T.sans(18, w: FontWeight.w700)),
      content: Text('This removes it from this phone. It cannot be undone.', style: T.sans(15, c: C.muted)),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted))),
        TextButton(
          onPressed: () {
            Navigator.pop(ctx);
            s.remove(doc);
          },
          child: Text('Delete', style: T.sans(15, w: FontWeight.w700, c: C.red)),
        ),
      ],
    ),
  );
}
