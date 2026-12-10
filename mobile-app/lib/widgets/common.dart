import 'dart:io';
import 'dart:math';
import 'package:flutter/material.dart';
import '../models.dart';
import '../theme.dart';

final _urduRe = RegExp(r'[؀-ۿ]');
bool hasUrdu(String s) => _urduRe.hasMatch(s);

class Tap extends StatelessWidget {
  const Tap({super.key, required this.child, this.onTap, this.onLongPress});
  final Widget child;
  final VoidCallback? onTap;
  final VoidCallback? onLongPress;

  @override
  Widget build(BuildContext context) => GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        onLongPress: onLongPress,
        child: child,
      );
}

/// A page whose content scrolls when it does not fit (small phone, big text, keyboard open),
/// and otherwise fills the screen with [top] at the top and [bottom] pinned to the bottom.
class FillScroll extends StatelessWidget {
  const FillScroll({super.key, required this.top, required this.bottom, this.padding = EdgeInsets.zero});
  final Widget top;
  final Widget bottom;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, c) => SingleChildScrollView(
          padding: padding,
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: max(0, c.maxHeight - padding.vertical)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [top, bottom],
            ),
          ),
        ),
      );
}

/// Shrinks a single line (big numbers, labels) to fit its space instead of overflowing.
class Fit extends StatelessWidget {
  const Fit(this.child, {super.key, this.alignment = Alignment.centerLeft});
  final Widget child;
  final AlignmentGeometry alignment;

  @override
  Widget build(BuildContext context) => FittedBox(fit: BoxFit.scaleDown, alignment: alignment, child: child);
}

class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, this.color = C.surface, this.selected = false, this.dark = false});
  final String text;
  final Color color;
  final bool selected;
  final bool dark;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.fromLTRB(12, 6, 12, 5),
        decoration: BoxDecoration(
          color: dark ? C.ink : color,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(9)),
          border: Border.all(
            color: selected ? C.ink : Colors.black.withOpacity(0.06),
            width: selected ? 1.5 : 1,
          ),
        ),
        child: Text(
          text,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: T.label(c: dark ? Colors.white : C.tabText, s: 10),
        ),
      );
}

class RiskBars extends StatelessWidget {
  const RiskBars(this.risk, {super.key, this.scale = 1});
  final Risk risk;
  final double scale;

  @override
  Widget build(BuildContext context) {
    // No risk: a green tick instead of bars, the same height as the bars.
    if (risk == Risk.safe) return Icon(Icons.check_circle, size: 15 * scale, color: C.safe);
    final n = switch (risk) {
      Risk.high => 3,
      Risk.medium => 2,
      Risk.low => 1,
      Risk.safe || Risk.none => 0,
    };
    return Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        for (var i = 0; i < 3; i++)
          Container(
            width: 4 * scale,
            height: (6 + 4 * i) * scale,
            margin: EdgeInsets.only(left: i == 0 ? 0 : 2 * scale),
            decoration: BoxDecoration(
              color: i < n ? risk.color : const Color(0xFFD9D7D1),
              borderRadius: BorderRadius.circular(1),
            ),
          ),
      ],
    );
  }
}

/// "▮▮ Medium risk" in a soft rounded chip of the risk's colour.
class RiskPill extends StatelessWidget {
  const RiskPill(this.risk, {super.key});
  final Risk risk;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.fromLTRB(11, 6, 13, 6),
        decoration: BoxDecoration(color: risk.tint, borderRadius: BorderRadius.circular(20)),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            RiskBars(risk, scale: 0.85),
            const SizedBox(width: 7),
            Flexible(
              child: Text(risk.label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13.5, w: FontWeight.w700, c: risk.color)),
            ),
          ],
        ),
      );
}

class ULink extends StatelessWidget {
  const ULink(this.text, {super.key, this.onTap, this.size = 16});
  final String text;
  final VoidCallback? onTap;
  final double size;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.only(bottom: 1),
          decoration: const BoxDecoration(
            border: Border(bottom: BorderSide(color: C.burgundy, width: 2)),
          ),
          child: Text(text, style: T.sans(size, w: FontWeight.w700)),
        ),
      );
}

class BigButton extends StatelessWidget {
  const BigButton(this.label, {super.key, this.onTap, this.light = false, this.enabled = true});
  final String label;
  final VoidCallback? onTap;
  final bool light;
  final bool enabled;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: enabled ? onTap : null,
        child: Opacity(
          opacity: enabled ? 1 : 0.4,
          child: Container(
            height: 58,
            alignment: Alignment.center,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(
              color: light ? C.surface : C.ink,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Fit(
              Text(label, maxLines: 1, style: T.sans(17, w: FontWeight.w700, c: light ? C.ink : Colors.white)),
              alignment: Alignment.center,
            ),
          ),
        ),
      );
}

class SegBar extends StatelessWidget {
  const SegBar({super.key, required this.items, required this.index, required this.onChanged});
  final List<String> items;
  final int index;
  final ValueChanged<int> onChanged;

  @override
  Widget build(BuildContext context) => Container(
        height: 46,
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(12)),
        child: Row(
          children: [
            for (var i = 0; i < items.length; i++)
              Expanded(
                child: Tap(
                  onTap: () => onChanged(i),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 160),
                    alignment: Alignment.center,
                    padding: const EdgeInsets.symmetric(horizontal: 6),
                    decoration: BoxDecoration(
                      color: i == index ? C.ink : Colors.transparent,
                      borderRadius: BorderRadius.circular(9),
                    ),
                    child: Fit(
                      Text(
                        items[i],
                        maxLines: 1,
                        style: hasUrdu(items[i])
                            ? T.urdu(15, c: i == index ? Colors.white : C.ink, w: FontWeight.w600, h: 1.4)
                            : T.sans(15, w: FontWeight.w700, c: i == index ? Colors.white : C.ink),
                      ),
                      alignment: Alignment.center,
                    ),
                  ),
                ),
              ),
          ],
        ),
      );
}

class LangToggle extends StatelessWidget {
  const LangToggle({super.key, required this.urdu, required this.onChanged, this.short = false, this.dark = false});
  final bool urdu;
  final ValueChanged<bool> onChanged;
  final bool short;
  final bool dark;

  @override
  Widget build(BuildContext context) {
    Widget cell(String t, bool on, bool isUrdu) => Tap(
          onTap: () => onChanged(isUrdu),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 9),
            decoration: BoxDecoration(
              color: on ? C.ink : Colors.transparent,
              borderRadius: BorderRadius.circular(9),
            ),
            child: isUrdu
                ? Text(t, style: T.urdu(14, c: on ? Colors.white : C.ink, h: 1.3))
                : Text(t, style: T.sans(14, w: FontWeight.w700, c: on ? Colors.white : C.ink)),
          ),
        );
    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(12)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [cell(short ? 'EN' : 'English', !urdu, false), cell('اردو', urdu, true)],
      ),
    );
  }
}

class TopBar extends StatelessWidget {
  const TopBar({super.key, this.close = false, this.title, this.trailing = const [], this.onBack, this.color});
  final bool close;
  final String? title;
  final List<Widget> trailing;
  final VoidCallback? onBack;
  final Color? color;

  @override
  Widget build(BuildContext context) => SizedBox(
        height: 56,
        child: Row(
          children: [
            TopIcon(close ? Icons.close : Icons.arrow_back, color: color ?? C.ink, onTap: onBack ?? () => Navigator.of(context).maybePop()),
            Expanded(
              child: title == null
                  ? const SizedBox()
                  : Center(
                      child: Text(
                        title!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: T.sans(17, w: FontWeight.w700, c: color ?? C.ink),
                      ),
                    ),
            ),
            ...trailing,
            if (trailing.isEmpty) const SizedBox(width: 12),
          ],
        ),
      );
}

class TopIcon extends StatelessWidget {
  const TopIcon(this.icon, {super.key, this.onTap, this.color = C.ink});
  final IconData icon;
  final VoidCallback? onTap;
  final Color color;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Icon(icon, size: 26, color: color),
        ),
      );
}

class DashedBox extends StatelessWidget {
  const DashedBox({super.key, this.child, this.radius = 14, this.color = const Color(0xFFCFCDC7), this.padding = EdgeInsets.zero, this.width, this.height, this.minHeight});
  final Widget? child;
  final double radius;
  final Color color;
  final EdgeInsets padding;
  final double? width;
  final double? height;
  final double? minHeight;

  @override
  Widget build(BuildContext context) => CustomPaint(
        painter: _DashPainter(radius, color),
        child: Container(
          width: width,
          height: height,
          constraints: minHeight == null ? null : BoxConstraints(minHeight: minHeight!),
          padding: padding,
          child: child,
        ),
      );
}

class _DashPainter extends CustomPainter {
  _DashPainter(this.radius, this.color);
  final double radius;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final path = Path()
      ..addRRect(RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(radius)));
    final p = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.2;
    for (final m in path.computeMetrics()) {
      var d = 0.0;
      while (d < m.length) {
        canvas.drawPath(m.extractPath(d, d + 3), p);
        d += 6;
      }
    }
  }

  @override
  bool shouldRepaint(covariant _DashPainter old) => old.color != color || old.radius != radius;
}

class ScanIcon extends StatelessWidget {
  const ScanIcon({super.key, this.color = C.ink, this.size = 26});
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size.square(size), painter: _ScanPainter(color));
}

class _ScanPainter extends CustomPainter {
  _ScanPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..strokeCap = StrokeCap.round;
    final w = s.width, a = w * 0.3, i = 2.0;
    final path = Path()
      ..moveTo(i, a)..lineTo(i, i)..lineTo(a, i)
      ..moveTo(w - a, i)..lineTo(w - i, i)..lineTo(w - i, a)
      ..moveTo(w - i, w - a)..lineTo(w - i, w - i)..lineTo(w - a, w - i)
      ..moveTo(a, w - i)..lineTo(i, w - i)..lineTo(i, w - a);
    canvas.drawPath(path, p);
    canvas.drawRRect(
      RRect.fromRectAndRadius(Rect.fromCenter(center: Offset(w / 2, w / 2), width: w * 0.36, height: w * 0.36), const Radius.circular(2)),
      p,
    );
  }

  @override
  bool shouldRepaint(covariant _ScanPainter old) => old.color != color;
}

class FolderLogo extends StatelessWidget {
  const FolderLogo({super.key, this.width = 64});
  final double width;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size(width, width * 0.8), painter: _FolderPainter());
}

class _FolderPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()..color = C.burgundy;
    canvas.drawRRect(
      RRect.fromRectAndCorners(Rect.fromLTWH(s.width * 0.08, 0, s.width * 0.4, s.height * 0.3),
          topLeft: const Radius.circular(6), topRight: const Radius.circular(6)),
      p,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(Rect.fromLTWH(0, s.height * 0.14, s.width, s.height * 0.86), const Radius.circular(7)),
      p,
    );
    final w = Paint()
      ..color = Colors.white
      ..strokeWidth = 2.4
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(Offset(s.width * 0.26, s.height * 0.56), Offset(s.width * 0.74, s.height * 0.56), w);
    canvas.drawLine(Offset(s.width * 0.26, s.height * 0.74), Offset(s.width * 0.58, s.height * 0.74), w);
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}

class Wave extends StatelessWidget {
  const Wave({super.key, required this.progress, this.height = 36, this.seed = 2});
  final double progress;
  final double height;
  final int seed;

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, c) {
        final n = max(8, (c.maxWidth / 6).floor());
        return Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            for (var i = 0; i < n; i++)
              Container(
                width: 3,
                height: 6 + (height - 6) * (0.5 + 0.5 * sin(i * 0.9 + seed)) * (0.35 + 0.65 * sin(i * 0.23 + 1).abs()),
                decoration: BoxDecoration(
                  color: i / n < progress ? C.ink : C.line,
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
          ],
        );
      });
}

class PillSwitch extends StatelessWidget {
  const PillSwitch({super.key, required this.value, required this.onChanged});
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: () => onChanged(!value),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 160),
          width: 54,
          height: 32,
          padding: const EdgeInsets.all(4),
          alignment: value ? Alignment.centerRight : Alignment.centerLeft,
          decoration: BoxDecoration(
            color: value ? C.ink : const Color(0xFFE3E1DC),
            borderRadius: BorderRadius.circular(16),
          ),
          child: Container(
            width: 24,
            height: 24,
            decoration: const BoxDecoration(color: Colors.white, shape: BoxShape.circle),
          ),
        ),
      );
}

class AppBottomNav extends StatelessWidget {
  const AppBottomNav({super.key, required this.index, required this.onTap});
  final int index;
  final ValueChanged<int> onTap;

  static const _items = [
    (Icons.home_outlined, Icons.home_rounded, 'Home'),
    (Icons.file_copy_outlined, Icons.file_copy, 'Documents'),
    (Icons.speaker_notes_outlined, Icons.speaker_notes, 'Ask'),
    (Icons.tune, Icons.tune, 'Settings'),
  ];

  @override
  Widget build(BuildContext context) => Container(
        decoration: const BoxDecoration(
          color: Colors.white,
          border: Border(top: BorderSide(color: C.line)),
        ),
        child: SafeArea(
          top: false,
          child: SizedBox(
            height: 66,
            child: Row(
              children: [
                for (var i = 0; i < _items.length; i++)
                  Expanded(
                    child: Tap(
                      onTap: () => onTap(i),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(i == index ? _items[i].$2 : _items[i].$1, size: 26, color: i == index ? C.ink : C.muted),
                          const SizedBox(height: 4),
                          Fit(
                            Text(
                              _items[i].$3,
                              maxLines: 1,
                              style: T.sans(12, w: i == index ? FontWeight.w700 : FontWeight.w400, c: i == index ? C.ink : C.muted),
                            ),
                            alignment: Alignment.center,
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      );
}

class SamplePaper extends StatelessWidget {
  const SamplePaper({super.key, required this.title, required this.subtitle});
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    Widget group(List<double> w) => Column(
          children: [
            for (final f in w)
              Align(
                alignment: Alignment.centerLeft,
                child: FractionallySizedBox(
                  widthFactor: f,
                  child: Container(height: 2.6, margin: const EdgeInsets.symmetric(vertical: 4.2), color: const Color(0xFFD2D0CA)),
                ),
              ),
          ],
        );
    return Container(
      color: const Color(0xFFF5F3EC),
      padding: const EdgeInsets.fromLTRB(20, 22, 20, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Center(child: Text(title, style: T.serif(9.5, w: FontWeight.w700, h: 1.2).copyWith(letterSpacing: 0.3))),
          Center(child: Text(subtitle, style: T.serif(8, c: C.muted, h: 1.6))),
          const SizedBox(height: 14),
          group([1, .97, .94, .62]),
          const SizedBox(height: 10),
          group([1, .98, .96, .9, .55]),
          const SizedBox(height: 10),
          group([1, .96, .94, .92, .6]),
          const SizedBox(height: 10),
          group([.9, .5]),
        ],
      ),
    );
  }
}

class PageThumb extends StatelessWidget {
  const PageThumb(this.page, {super.key, required this.w, required this.h, this.fit = BoxFit.cover});
  final ScanPage page;
  final double w;
  final double h;
  final BoxFit fit;

  @override
  Widget build(BuildContext context) => Container(
        width: w,
        height: h,
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(color: const Color(0xFFF5F3EC), borderRadius: BorderRadius.circular(4)),
        child: _inner(),
      );

  Widget _inner() {
    final p = page.path;
    if (p != null && !page.isFile) {
      return Image.file(File(p), fit: fit, width: w, height: h, errorBuilder: (_, __, ___) => _lines());
    }
    return _lines();
  }

  Widget _lines() => Padding(
        padding: EdgeInsets.all(w * 0.14),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            for (var i = 0; i < 6; i++)
              Container(
                height: 2,
                margin: const EdgeInsets.symmetric(vertical: 2.5),
                width: (w * 0.72) * (i == 5 ? 0.5 : 1),
                color: const Color(0xFFCFCDC7),
              ),
          ],
        ),
      );
}

/// The Scan / File / Photos tiles on Home and Documents.
Widget actionTile(IconData icon, String label, bool primary, {bool scan = false}) => Container(
      // At least 76 tall; grows with the app's larger text sizes instead of clipping the label.
      constraints: const BoxConstraints(minHeight: 76),
      padding: const EdgeInsets.fromLTRB(14, 14, 10, 12),
      decoration: BoxDecoration(
        color: primary ? C.ink : C.surface,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          scan ? ScanIcon(color: primary ? Colors.white : C.ink, size: 24) : Icon(icon, size: 24, color: primary ? Colors.white : C.ink),
          const SizedBox(height: 8),
          Fit(Text(label, maxLines: 1, style: T.sans(16, w: FontWeight.w700, c: primary ? Colors.white : C.ink))),
        ],
      ),
    );
