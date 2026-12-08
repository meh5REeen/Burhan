import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../services/importer.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/folder_stack.dart';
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
    final shown = s.docs.where((d) => d.status != DocStatus.failed).take(3).toList().reversed.toList();
    final count = s.docs.where((d) => d.status != DocStatus.analyzing).length;
    final flagged = s.attentionClauses;

    return SafeArea(
      bottom: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 14, 24, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Row(children: [
                  const FolderLogo(width: 26),
                  const SizedBox(width: 10),
                  Text('BURHAN', style: T.sans(14, w: FontWeight.w800, ls: 3.6)),
                ]),
                Tap(
                  onTap: () => showLogOutSheet(context),
                  child: Container(
                    width: 38,
                    height: 38,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(shape: BoxShape.circle, border: Border.all(color: C.ink, width: 1.5)),
                    child: Text(s.userName.isEmpty ? 'A' : s.userName[0], style: T.sans(15, w: FontWeight.w600)),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 34),
            Text(
              s.userName.isEmpty ? _greeting() : '${_greeting()}, ${s.userName}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: T.sans(16.5, c: C.muted),
            ),
            const SizedBox(height: 4),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 170),
                  child: Fit(Text('$flagged', maxLines: 1, style: T.head(150).copyWith(height: 0.95, letterSpacing: -9))),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.only(top: 14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('clauses to look at before you sign', style: T.sans(22, w: FontWeight.w600, ls: -0.5, h: 1.18)),
                        const SizedBox(height: 14),
                        Row(children: [
                          ULink('Review', onTap: () {
                            final hit = s.docs.where((x) => x.risk == Risk.high && x.status == DocStatus.ready);
                            if (hit.isNotEmpty) openDoc(context, hit.first, tab: 2);
                          }),
                          const SizedBox(width: 10),
                          const RiskBars(Risk.high),
                        ]),
                      ],
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 36),
            Row(
              children: [
                Expanded(flex: 8, child: _action(Icons.crop_free, 'Scan', true, () => openScanner(context), scan: true)),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _action(Icons.file_upload_outlined, 'File', false, () => pickFile(context))),
                const SizedBox(width: 10),
                Expanded(flex: 5, child: _action(Icons.image_outlined, 'Photos', false, () => pickPhotos(context))),
              ],
            ),
            const SizedBox(height: 40),
            Tap(
              onTap: () => s.setTab(1),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Flexible(
                    child: Text.rich(
                      TextSpan(children: [
                        TextSpan(text: 'Your documents', style: T.sans(16, w: FontWeight.w600)),
                        TextSpan(text: ' $count', style: T.sans(16, c: C.muted)),
                      ]),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  const Icon(Icons.arrow_forward, size: 24),
                ],
              ),
            ),
            const SizedBox(height: 4),
            if (shown.isNotEmpty)
              FolderStack(
                docs: shown,
                perspective: true,
                step: 88,
                onTap: (d) => openDoc(context, d),
                onLongPress: (d) => showDocActions(context, d),
              ),
          ],
        ),
      ),
    );
  }

  Widget _action(IconData icon, String label, bool primary, VoidCallback onTap, {bool scan = false}) => Tap(
        onTap: onTap,
        child: actionTile(icon, label, primary, scan: scan),
      );
}
