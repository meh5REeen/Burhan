import 'dart:math';
import 'package:flutter/material.dart';
import '../models.dart';
import '../theme.dart';
import 'common.dart';

class FolderStack extends StatelessWidget {
  const FolderStack({
    super.key,
    required this.docs,
    required this.onTap,
    this.onLongPress,
    this.perspective = false,
    this.step = 88,
  });

  final List<LegalDoc> docs;
  final void Function(LegalDoc) onTap;
  final void Function(LegalDoc)? onLongPress;
  final bool perspective;
  final double step;

  static const _tabH = 24.0;
  static const _cardH = 150.0;
  static const _tabMaxW = 132.0;

  /// Where each folder's tab sits, as a share of the width, kept far enough from the right edge
  /// that the tab is always fully on screen.
  static double _tabLeft(int i, double width) {
    final f = const [0.05, 0.38, 0.62][i % 3];
    return (width * f).clamp(12.0, max(12.0, width - _tabMaxW - 8)).toDouble();
  }

  @override
  Widget build(BuildContext context) {
    // Each card shows a strip of `step` before the next folder (and its tab) covers it.
    // Make that strip tall enough for the title and subtitle at the current text size.
    final ts = MediaQuery.textScalerOf(context);
    final text = ts.scale(perspective ? 23 : 20) * 1.25 + 4 + ts.scale(14.5) * 1.25;
    final step = max(this.step, 18 + text + 12 + _tabH);
    final height = _tabH + step * (docs.length - 1) + max(_cardH, step + 30);
    return LayoutBuilder(
      builder: (context, c) => SizedBox(
        height: height,
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            for (var i = 0; i < docs.length; i++) ..._item(i, c.maxWidth, step),
          ],
        ),
      ),
    );
  }

  List<Widget> _item(int i, double width, double step) {
    final d = docs[i];
    final top = _tabH + step * i;
    // Spread the front cards out a little, but never past the screen padding.
    final out = perspective ? -min(6.0 * i, 12.0) : 0.0;
    final last = i == docs.length - 1;
    return [
      Positioned(
        top: top,
        left: out,
        right: out,
        height: max(_cardH, step + 30),
        child: Tap(
          onTap: () => onTap(d),
          onLongPress: onLongPress == null ? null : () => onLongPress!(d),
          child: Container(
            padding: const EdgeInsets.fromLTRB(20, 18, 20, 0),
            decoration: BoxDecoration(
              color: d.kind.tint,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: Colors.black.withOpacity(0.05)),
              boxShadow: [BoxShadow(color: Colors.black.withOpacity(0.05), blurRadius: 8, offset: const Offset(0, -2))],
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      // One line each: the next folder covers anything below the visible strip.
                      Text(
                        d.title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: T.sans(last && perspective ? 23 : 20, w: FontWeight.w700, ls: -0.4),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${d.subtitle}${perspective ? '' : ' · ${fmtDate(d.date)}'}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: T.sans(14.5, c: C.muted),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                Padding(padding: const EdgeInsets.only(top: 6), child: _trailing(d)),
              ],
            ),
          ),
        ),
      ),
      Positioned(
        top: top - _tabH + 1,
        left: out + _tabLeft(i, width),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: _tabMaxW),
          child: Tap(onTap: () => onTap(d), child: Tag(d.kind.tag, color: d.kind.tint)),
        ),
      ),
    ];
  }

  Widget _trailing(LegalDoc d) {
    switch (d.status) {
      case DocStatus.analyzing:
        return Container(
          width: 64,
          height: 3,
          decoration: BoxDecoration(color: const Color(0xFFDAD8D2), borderRadius: BorderRadius.circular(2)),
          alignment: Alignment.centerLeft,
          child: FractionallySizedBox(
            widthFactor: d.progress.clamp(0.0, 1.0).toDouble(),
            child: Container(decoration: BoxDecoration(color: C.ink, borderRadius: BorderRadius.circular(2))),
          ),
        );
      case DocStatus.failed:
        return const Icon(Icons.error_outline, color: C.red, size: 24);
      case DocStatus.ready:
        return RiskBars(d.risk);
    }
  }
}
