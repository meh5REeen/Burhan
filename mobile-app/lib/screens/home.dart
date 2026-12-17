import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../services/importer.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/doc_row.dart';
import 'doc_actions.dart';
import 'logout_sheet.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  String _greeting() {
    final h = DateTime.now().hour;
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    final shown = s.docs.where((d) => d.status != DocStatus.failed).take(3).toList();
    final count = s.docs.where((d) => d.status != DocStatus.analyzing).length;
    final flagged = s.attentionClauses;
    final ready = s.docs.where((d) => d.status == DocStatus.ready);
    final high = ready.where((d) => d.risk == Risk.high).length;
    final unclear = ready.where((d) => d.risk == Risk.medium).length;
    final name = s.userName;

    void review() {
      final hit = s.docs.where((x) => x.risk == Risk.high && x.status == DocStatus.ready);
      if (hit.isNotEmpty) openDoc(context, hit.first, tab: 2);
    }

    return SafeArea(
      bottom: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(_greeting(), style: T.sans(13, c: C.muted)),
                      if (name.isNotEmpty) Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(20, w: FontWeight.w700, ls: -0.3, h: 1.25)),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                Tap(
                  onTap: () => showLogOutSheet(context),
                  child: Container(
                    width: 44,
                    height: 44,
                    alignment: Alignment.center,
                    decoration: const BoxDecoration(shape: BoxShape.circle, color: C.brandSoft),
                    child: Text(name.isEmpty ? 'A' : name[0].toUpperCase(), style: T.sans(16, w: FontWeight.w800, c: C.brand)),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 18),
            Tap(
              onTap: review,
              child: Container(
                width: double.infinity,
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(R.lg)),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text('Needs your attention', style: T.sans(13, w: FontWeight.w600, c: Colors.white.withOpacity(0.8))),
                        const Icon(Icons.arrow_forward_rounded, size: 22, color: Colors.white),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text('$flagged', style: T.sans(46, w: FontWeight.w800, c: Colors.white, ls: -1.5, h: 1)),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: Text('clauses to check before you sign', style: T.sans(15, c: Colors.white.withOpacity(0.92), h: 1.3)),
                          ),
                        ),
                      ],
                    ),
                    if (high > 0 || unclear > 0) ...[
                      const SizedBox(height: 14),
                      Wrap(spacing: 8, runSpacing: 8, children: [
                        if (high > 0) _onGreenChip('$high high risk', const Color(0xFFF49C88), const Color(0xFFFFD9D1)),
                        if (unclear > 0) _onGreenChip('$unclear unclear', const Color(0xFFE7B25C), const Color(0xFFF8DDA8)),
                      ]),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(flex: 8, child: _action(Icons.crop_free, 'Scan', true, () => openScanner(context), scan: true)),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _action(Icons.file_upload_outlined, 'File', false, () => pickFile(context))),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _action(Icons.image_outlined, 'Photos', false, () => pickPhotos(context))),
              ],
            ),
            const SizedBox(height: 24),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Flexible(
                  child: Text.rich(
                    TextSpan(children: [
                      TextSpan(text: 'Recent documents', style: T.sans(16, w: FontWeight.w700)),
                      TextSpan(text: ' $count', style: T.sans(16, c: C.muted)),
                    ]),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                ULink('See all', onTap: () => s.setTab(1)),
              ],
            ),
            const SizedBox(height: 12),
            for (final d in shown) DocRow(d, onTap: () => openDoc(context, d), onLongPress: () => showDocActions(context, d)),
          ],
        ),
      ),
    );
  }

  Widget _onGreenChip(String text, Color dot, Color fg) => Container(
        padding: const EdgeInsets.fromLTRB(10, 5, 12, 5),
        decoration: BoxDecoration(color: Colors.white.withOpacity(0.14), borderRadius: BorderRadius.circular(999)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Container(width: 8, height: 8, decoration: BoxDecoration(color: dot, shape: BoxShape.circle)),
          const SizedBox(width: 6),
          Text(text, style: T.sans(12, w: FontWeight.w700, c: fg)),
        ]),
      );

  Widget _action(IconData icon, String label, bool primary, VoidCallback onTap, {bool scan = false}) => Tap(
        onTap: onTap,
        child: actionTile(icon, label, primary, scan: scan),
      );
}
