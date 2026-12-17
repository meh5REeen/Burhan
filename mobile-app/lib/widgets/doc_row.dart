import 'package:flutter/material.dart';
import '../models.dart';
import '../theme.dart';
import 'common.dart';

IconData docIcon(DocKind k) => switch (k) {
      DocKind.employment => Icons.work_rounded,
      DocKind.nda => Icons.lock_rounded,
      DocKind.tenancy => Icons.home_rounded,
      DocKind.sale => Icons.real_estate_agent_rounded,
      DocKind.service => Icons.build_rounded,
      DocKind.agreement => Icons.handshake_rounded,
      DocKind.other => Icons.description_rounded,
    };

/// One document in a list: an icon tile tinted by the document's risk, title and details, and a status chip.
class DocRow extends StatelessWidget {
  const DocRow(this.doc, {super.key, required this.onTap, this.onLongPress, this.showDate = false});
  final LegalDoc doc;
  final VoidCallback onTap;
  final VoidCallback? onLongPress;
  final bool showDate;

  (Color, Color) get _tone => switch (doc.status) {
        DocStatus.failed => (C.redTint, C.red),
        DocStatus.analyzing => (C.surface, C.muted),
        DocStatus.ready => switch (doc.risk) {
            Risk.high => (C.redTint, C.red),
            Risk.medium => (C.amberTint, C.amber),
            Risk.low || Risk.safe => (C.greenTint, C.green),
            Risk.none => (C.surface, C.muted),
          },
      };

  @override
  Widget build(BuildContext context) {
    final (bg, fg) = _tone;
    final failed = doc.status == DocStatus.failed;
    final sub = switch (doc.status) {
      DocStatus.failed => doc.error ?? 'Couldn’t read this document',
      DocStatus.analyzing => 'Reading pages…',
      DocStatus.ready => showDate ? '${doc.subtitle} · ${fmtDate(doc.date)}' : doc.subtitle,
    };
    return Tap(
      onTap: onTap,
      onLongPress: onLongPress,
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.md)),
        child: Row(
          children: [
            IconTile(failed ? Icons.error_rounded : docIcon(doc.kind), bg: bg, color: fg),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(doc.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700)),
                  const SizedBox(height: 2),
                  Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, c: failed ? C.red : C.muted, w: failed ? FontWeight.w600 : FontWeight.w400)),
                ],
              ),
            ),
            const SizedBox(width: 10),
            _trailing(),
          ],
        ),
      ),
    );
  }

  Widget _trailing() {
    switch (doc.status) {
      case DocStatus.analyzing:
        return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.end, children: [
          Text('${(doc.progress.clamp(0.0, 1.0) * 100).round()}%', style: T.sans(13, w: FontWeight.w700, c: C.muted)),
          const SizedBox(height: 6),
          Container(
            width: 56,
            height: 6,
            decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(999)),
            alignment: Alignment.centerLeft,
            child: FractionallySizedBox(
              widthFactor: doc.progress.clamp(0.0, 1.0).toDouble(),
              child: Container(decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(999))),
            ),
          ),
        ]);
      case DocStatus.failed:
        return const Icon(Icons.more_horiz_rounded, color: C.faint);
      case DocStatus.ready:
        return doc.risk == Risk.none ? const SizedBox.shrink() : StatusChip.risk(doc.risk);
    }
  }
}
