import 'package:flutter/material.dart';

import '../clause_format.dart';
import '../theme.dart';

/// Clause text laid out like a printed contract: paragraphs reflowed, numbers in their own column with the text
/// hanging beside them, section titles in bold.
class ClauseText extends StatelessWidget {
  const ClauseText(this.text, {super.key, this.size = 16.5});
  final String text;
  final double size;

  @override
  Widget build(BuildContext context) {
    final urdu = isUrdu(text);
    final blocks = clauseBlocks(text);
    if (blocks.isEmpty) return const SizedBox.shrink();
    final body = urdu ? T.urdu(size + 1, h: 2.0) : T.serif(size, h: 1.55);
    final title = urdu ? T.urdu(size + 1, w: FontWeight.w700, h: 2.0) : T.sans(size - 1, w: FontWeight.w700, h: 1.4);
    final number = T.sans(size - 2.5, w: FontWeight.w700, c: C.muted, h: (body.height ?? 1.5) * size / (size - 2.5));

    // Width of the number column: the widest marker, measured at the user's text size.
    final scaler = MediaQuery.textScalerOf(context);
    var gutter = 0.0;
    for (final b in blocks) {
      if (b.marker == null) continue;
      final tp = TextPainter(
        text: TextSpan(text: b.marker, style: number),
        textDirection: TextDirection.ltr,
        textScaler: scaler,
        maxLines: 1,
      )..layout();
      if (tp.width > gutter) gutter = tp.width;
    }
    if (gutter > 0) gutter += 12;

    final children = <Widget>[];
    for (var i = 0; i < blocks.length; i++) {
      final b = blocks[i];
      if (i > 0) children.add(SizedBox(height: b.heading ? 16 : (blocks[i - 1].heading ? 6 : 12)));
      final content = Text(b.text, style: b.heading ? title : body);
      children.add(gutter == 0
          ? content
          : Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: gutter,
                  // A section title's number takes the title's style, so both sit on one line.
                  child: b.marker == null
                      ? null
                      : Text(b.marker!, maxLines: 1, softWrap: false, overflow: TextOverflow.visible, style: b.heading ? title : number),
                ),
                Expanded(child: content),
              ],
            ));
    }
    return Directionality(
      textDirection: urdu ? TextDirection.rtl : TextDirection.ltr,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}
