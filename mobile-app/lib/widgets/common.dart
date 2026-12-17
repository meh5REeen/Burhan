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
  const FillScroll(
      {super.key,
      required this.top,
      required this.bottom,
      this.padding = EdgeInsets.zero});
  final Widget top;
  final Widget bottom;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, c) => SingleChildScrollView(
          padding: padding,
          child: ConstrainedBox(
            constraints: BoxConstraints(
                minHeight: max(0, c.maxHeight - padding.vertical)),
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
  Widget build(BuildContext context) =>
      FittedBox(fit: BoxFit.scaleDown, alignment: alignment, child: child);
}

/// A small rounded label or filter pill. [selected] and [dark] both give the dark "on" look.
class Tag extends StatelessWidget {
  const Tag(this.text,
      {super.key,
      this.color = C.paper,
      this.selected = false,
      this.dark = false});
  final String text;
  final Color color;
  final bool selected;
  final bool dark;

  @override
  Widget build(BuildContext context) {
    final on = selected || dark;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
      decoration: BoxDecoration(
        color: on ? C.ink : color,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: T.sans(13, w: FontWeight.w600, c: on ? Colors.white : C.tabText),
      ),
    );
  }
}

/// White rounded card, the basic surface of the app.
class AppCard extends StatelessWidget {
  const AppCard({
    super.key,
    required this.child,
    this.color = C.paper,
    this.padding = const EdgeInsets.all(18),
    this.radius = R.lg,
    this.outline,
  });
  final Widget child;
  final Color color;
  final EdgeInsetsGeometry padding;
  final double radius;
  final Color? outline;

  @override
  Widget build(BuildContext context) => Container(
        padding: padding,
        decoration: BoxDecoration(
          color: color,
          borderRadius: BorderRadius.circular(radius),
          border:
              outline == null ? null : Border.all(color: outline!, width: 1.5),
        ),
        child: child,
      );
}

/// A rounded square holding an icon, tinted with [bg] (document rows, tiles, dialogs).
class IconTile extends StatelessWidget {
  const IconTile(this.icon,
      {super.key,
      this.bg = C.brandSoft,
      this.color = C.brand,
      this.size = 44,
      this.iconSize = 22});
  final IconData icon;
  final Color bg;
  final Color color;
  final double size;
  final double iconSize;

  @override
  Widget build(BuildContext context) => Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
            color: bg, borderRadius: BorderRadius.circular(size * 0.32)),
        child: Icon(icon, size: iconSize, color: color),
      );
}

/// Status chip: icon + label on a soft tint. Use [StatusChip.risk] for a [Risk].
class StatusChip extends StatelessWidget {
  const StatusChip(this.label,
      {super.key, this.icon, this.color = C.muted, this.bg = C.surface});
  final String label;
  final IconData? icon;
  final Color color;
  final Color bg;

  factory StatusChip.risk(Risk risk, {Key? key}) {
    final (icon, label) = switch (risk) {
      Risk.high => (Icons.priority_high_rounded, risk.label),
      Risk.medium => (Icons.help_rounded, risk.label),
      Risk.low => (Icons.info_rounded, risk.label),
      Risk.safe => (Icons.check_circle_rounded, risk.label),
      Risk.none => (null, risk.label),
    };
    return StatusChip(label,
        key: key, icon: icon, color: risk.color, bg: risk.tint);
  }

  @override
  Widget build(BuildContext context) => Container(
        padding: EdgeInsets.fromLTRB(icon == null ? 12 : 9, 5, 12, 5),
        decoration:
            BoxDecoration(color: bg, borderRadius: BorderRadius.circular(999)),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (icon != null) ...[
              Icon(icon, size: 16, color: color),
              const SizedBox(width: 6)
            ],
            Flexible(
              child: Text(label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: T.sans(12, w: FontWeight.w700, c: color)),
            ),
          ],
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
    if (risk == Risk.safe)
      return Icon(Icons.check_circle_rounded, size: 15 * scale, color: C.safe);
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

/// "High risk" etc. in a soft rounded chip of the risk's colour.
class RiskPill extends StatelessWidget {
  const RiskPill(this.risk, {super.key});
  final Risk risk;

  @override
  Widget build(BuildContext context) => StatusChip.risk(risk);
}

/// Text link in the brand colour.
class ULink extends StatelessWidget {
  const ULink(this.text, {super.key, this.onTap, this.size = 15});
  final String text;
  final VoidCallback? onTap;
  final double size;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: onTap,
        child: Text(text, style: T.sans(size, w: FontWeight.w700, c: C.brand)),
      );
}

/// The full-width pill button. Brand green by default; [light] is the white secondary button;
/// [danger] is the coral one for destructive actions.
class BigButton extends StatelessWidget {
  const BigButton(this.label,
      {super.key,
      this.onTap,
      this.light = false,
      this.enabled = true,
      this.danger = false,
      this.icon});
  final String label;
  final VoidCallback? onTap;
  final bool light;
  final bool enabled;
  final bool danger;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final fg = light ? C.ink : Colors.white;
    return Tap(
      onTap: enabled ? onTap : null,
      child: Opacity(
        opacity: enabled ? 1 : 0.4,
        child: Container(
          height: 54,
          alignment: Alignment.center,
          padding: const EdgeInsets.symmetric(horizontal: 20),
          decoration: BoxDecoration(
            color: light ? C.paper : (danger ? C.red : C.brand),
            borderRadius: BorderRadius.circular(999),
            border: light ? Border.all(color: C.line) : null,
          ),
          child: Fit(
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 22, color: fg),
                  const SizedBox(width: 8)
                ],
                Text(label,
                    maxLines: 1, style: T.sans(16, w: FontWeight.w700, c: fg)),
              ],
            ),
            alignment: Alignment.center,
          ),
        ),
      ),
    );
  }
}

class SegBar extends StatelessWidget {
  const SegBar(
      {super.key,
      required this.items,
      required this.index,
      required this.onChanged});
  final List<String> items;
  final int index;
  final ValueChanged<int> onChanged;

  @override
  Widget build(BuildContext context) => Container(
        height: 46,
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(
            color: C.surface, borderRadius: BorderRadius.circular(999)),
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
                      color: i == index ? C.paper : Colors.transparent,
                      borderRadius: BorderRadius.circular(999),
                      boxShadow: i == index ? Shadows.pop : null,
                    ),
                    child: Fit(
                      Text(
                        items[i],
                        maxLines: 1,
                        style: hasUrdu(items[i])
                            ? T.urdu(15,
                                c: i == index ? C.ink : C.muted,
                                w: FontWeight.w600,
                                h: 1.4)
                            : T.sans(14,
                                w: FontWeight.w700,
                                c: i == index ? C.ink : C.muted),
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
  const LangToggle(
      {super.key,
      required this.urdu,
      required this.onChanged,
      this.short = false,
      this.dark = false});
  final bool urdu;
  final ValueChanged<bool> onChanged;
  final bool short;
  final bool dark;

  @override
  Widget build(BuildContext context) {
    Widget cell(String t, bool on, bool isUrdu) => Tap(
          onTap: () => onChanged(isUrdu),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            decoration: BoxDecoration(
              color: on ? C.paper : Colors.transparent,
              borderRadius: BorderRadius.circular(999),
              boxShadow: on ? Shadows.pop : null,
            ),
            child: isUrdu
                ? Text(t, style: T.urdu(14, c: on ? C.ink : C.muted, h: 1.3))
                : Text(t,
                    style: T.sans(13.5,
                        w: FontWeight.w700, c: on ? C.ink : C.muted)),
          ),
        );
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
          color: C.surface, borderRadius: BorderRadius.circular(999)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          cell(short ? 'EN' : 'English', !urdu, false),
          cell('اردو', urdu, true)
        ],
      ),
    );
  }
}

class TopBar extends StatelessWidget {
  const TopBar(
      {super.key,
      this.close = false,
      this.title,
      this.trailing = const [],
      this.onBack,
      this.color});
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
            TopIcon(close ? Icons.close_rounded : Icons.arrow_back_rounded,
                color: color ?? C.ink,
                onTap: onBack ?? () => Navigator.of(context).maybePop()),
            Expanded(
              child: title == null
                  ? const SizedBox()
                  : Center(
                      child: Text(
                        title!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style:
                            T.sans(16, w: FontWeight.w700, c: color ?? C.ink),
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
  Widget build(BuildContext context) {
    // On dark screens (camera) the icons are white: use a translucent circle instead of a white one.
    final onDark = color == Colors.white;
    return Tap(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(6),
        child: Container(
          width: 44,
          height: 44,
          decoration: BoxDecoration(
              color: onDark ? Colors.white.withOpacity(0.12) : C.paper,
              shape: BoxShape.circle),
          child: Icon(icon, size: 22, color: color),
        ),
      ),
    );
  }
}

class DashedBox extends StatelessWidget {
  const DashedBox(
      {super.key,
      this.child,
      this.radius = 14,
      this.color = const Color(0xFFCFCDC7),
      this.padding = EdgeInsets.zero,
      this.width,
      this.height,
      this.minHeight});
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
          constraints:
              minHeight == null ? null : BoxConstraints(minHeight: minHeight!),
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
      ..addRRect(
          RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(radius)));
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
  bool shouldRepaint(covariant _DashPainter old) =>
      old.color != color || old.radius != radius;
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
      ..moveTo(i, a)
      ..lineTo(i, i)
      ..lineTo(a, i)
      ..moveTo(w - a, i)
      ..lineTo(w - i, i)
      ..lineTo(w - i, a)
      ..moveTo(w - i, w - a)
      ..lineTo(w - i, w - i)
      ..lineTo(w - a, w - i)
      ..moveTo(a, w - i)
      ..lineTo(i, w - i)
      ..lineTo(i, w - a);
    canvas.drawPath(path, p);
    canvas.drawRRect(
      RRect.fromRectAndRadius(
          Rect.fromCenter(
              center: Offset(w / 2, w / 2), width: w * 0.36, height: w * 0.36),
          const Radius.circular(2)),
      p,
    );
  }

  @override
  bool shouldRepaint(covariant _ScanPainter old) => old.color != color;
}

class FolderLogo extends StatelessWidget {
  const FolderLogo({super.key, this.width = 64, this.background = C.brand});
  final double width;

  @override
  Widget build(BuildContext context) => CustomPaint(
      size: Size.square(width), painter: _FolderPainter(background));

  /// Fill of the rounded square. On the green splash screen pass a different colour so it stays visible.
  final Color background;
}

/// A green rounded square with a white folder and a tick (the design's 48 x 48 logo, scaled).
class _FolderPainter extends CustomPainter {
  _FolderPainter(this.background);
  final Color background;

  @override
  void paint(Canvas canvas, Size s) {
    final k = s.width / 48;
    canvas.drawRRect(
        RRect.fromRectAndRadius(Offset.zero & s, Radius.circular(15 * k)),
        Paint()..color = background);
    final r = Radius.circular(3 * k);
    final folder = Path()
      ..moveTo(14 * k, 15.5 * k)
      ..arcToPoint(Offset(17 * k, 12.5 * k), radius: r)
      ..lineTo(24.5 * k, 12.5 * k)
      ..lineTo(27.5 * k, 15.5 * k)
      ..lineTo(31 * k, 15.5 * k)
      ..arcToPoint(Offset(34 * k, 18.5 * k), radius: r)
      ..lineTo(34 * k, 32 * k)
      ..arcToPoint(Offset(31 * k, 35 * k), radius: r)
      ..lineTo(17 * k, 35 * k)
      ..arcToPoint(Offset(14 * k, 32 * k), radius: r)
      ..close();
    canvas.drawPath(folder, Paint()..color = Colors.white);
    final tick = Path()
      ..moveTo(19 * k, 23.5 * k)
      ..lineTo(22.2 * k, 26.7 * k)
      ..lineTo(29 * k, 20 * k);
    canvas.drawPath(
      tick,
      Paint()
        ..color = background
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.6 * k
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round,
    );
  }

  @override
  bool shouldRepaint(covariant _FolderPainter old) =>
      old.background != background;
}

class Wave extends StatelessWidget {
  const Wave(
      {super.key, required this.progress, this.height = 36, this.seed = 2});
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
                height: 6 +
                    (height - 6) *
                        (0.5 + 0.5 * sin(i * 0.9 + seed)) *
                        (0.35 + 0.65 * sin(i * 0.23 + 1).abs()),
                decoration: BoxDecoration(
                  color: i / n < progress ? C.brand : const Color(0xFFD5D2CB),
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
          width: 50,
          height: 30,
          padding: const EdgeInsets.all(3),
          alignment: value ? Alignment.centerRight : Alignment.centerLeft,
          decoration: BoxDecoration(
            color: value ? C.brand : C.switchOff,
            borderRadius: BorderRadius.circular(15),
          ),
          child: Container(
            width: 24,
            height: 24,
            decoration: BoxDecoration(
                color: Colors.white,
                shape: BoxShape.circle,
                boxShadow: Shadows.pop),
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
    (Icons.folder_outlined, Icons.folder_rounded, 'Documents'),
    (Icons.forum_outlined, Icons.forum_rounded, 'Ask'),
    (Icons.settings_outlined, Icons.settings_rounded, 'Settings'),
  ];

  @override
  Widget build(BuildContext context) => Container(
        decoration: BoxDecoration(
          color: C.paper,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
          boxShadow: Shadows.nav,
        ),
        child: SafeArea(
          top: false,
          child: SizedBox(
            height: 70,
            child: Row(
              children: [
                for (var i = 0; i < _items.length; i++)
                  Expanded(
                    child: Tap(
                      onTap: () => onTap(i),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Container(
                            padding: const EdgeInsets.symmetric(
                                horizontal: 16, vertical: 4),
                            decoration: BoxDecoration(
                              color:
                                  i == index ? C.brandSoft : Colors.transparent,
                              borderRadius: BorderRadius.circular(999),
                            ),
                            child: Icon(
                                i == index ? _items[i].$2 : _items[i].$1,
                                size: 24,
                                color: i == index ? C.brand : C.faint),
                          ),
                          const SizedBox(height: 3),
                          Fit(
                            Text(
                              _items[i].$3,
                              maxLines: 1,
                              style: T.sans(11,
                                  w: FontWeight.w600,
                                  c: i == index ? C.ink : C.faint),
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
                  child: Container(
                      height: 2.6,
                      margin: const EdgeInsets.symmetric(vertical: 4.2),
                      color: const Color(0xFFD2D0CA)),
                ),
              ),
          ],
        );
    return Container(
      color: const Color(0xFFF5F3EC),
      padding: const EdgeInsets.fromLTRB(20, 22, 20, 12),
      child: ClipRect(
        child: SingleChildScrollView(
          physics: const NeverScrollableScrollPhysics(),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Center(
                  child: Text(title,
                      style: T
                          .serif(9.5, w: FontWeight.w700, h: 1.2)
                          .copyWith(letterSpacing: 0.3))),
              Center(
                  child: Text(subtitle, style: T.serif(8, c: C.muted, h: 1.6))),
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
        ),
      ),
    );
  }
}

class PageThumb extends StatelessWidget {
  const PageThumb(this.page,
      {super.key, required this.w, required this.h, this.fit = BoxFit.cover});
  final ScanPage page;
  final double w;
  final double h;
  final BoxFit fit;

  @override
  Widget build(BuildContext context) => Container(
        width: w,
        height: h,
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(
            color: const Color(0xFFF5F3EC),
            borderRadius: BorderRadius.circular(4)),
        child: _inner(),
      );

  Widget _inner() {
    final p = page.path;
    if (p != null && !page.isFile) {
      return Image.file(File(p),
          fit: fit,
          width: w,
          height: h,
          errorBuilder: (_, __, ___) => _lines());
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
Widget actionTile(IconData icon, String label, bool primary,
        {bool scan = false}) =>
    Container(
      // At least 76 tall; grows with the app's larger text sizes instead of clipping the label.
      constraints: const BoxConstraints(minHeight: 76),
      padding: const EdgeInsets.fromLTRB(14, 14, 10, 12),
      decoration: BoxDecoration(
        color: primary ? C.ink : C.paper,
        borderRadius: BorderRadius.circular(R.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          scan
              ? ScanIcon(color: primary ? Colors.white : C.ink, size: 24)
              : Icon(icon, size: 24, color: primary ? Colors.white : C.ink),
          const SizedBox(height: 8),
          Fit(Text(label,
              maxLines: 1,
              style: T.sans(16,
                  w: FontWeight.w700, c: primary ? Colors.white : C.ink))),
        ],
      ),
    );

/// The small grey bar at the top of a bottom sheet.
class SheetGrab extends StatelessWidget {
  const SheetGrab({super.key});

  @override
  Widget build(BuildContext context) => Center(
        child: Container(
            width: 40,
            height: 5,
            decoration: BoxDecoration(
                color: const Color(0xFFCFCCC5),
                borderRadius: BorderRadius.circular(3))),
      );
}

/// Opens a rounded bottom sheet in the app's style (mint background, drag handle, safe area).
Future<T?> showAppSheet<T>(BuildContext context,
        {required WidgetBuilder builder}) =>
    showModalBottomSheet<T>(
      context: context,
      backgroundColor: C.bg,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(R.sheet))),
      builder: (ctx) => SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SheetGrab(),
              const SizedBox(height: 16),
              builder(ctx)
            ],
          ),
        ),
      ),
    );

/// A confirmation dialog: icon tile, title, text, and a main action with Cancel under it.
/// [danger] makes the main action coral (for deleting).
Future<void> showAppDialog(
  BuildContext context, {
  required IconData icon,
  required String title,
  required String body,
  required String action,
  required VoidCallback onAction,
  bool danger = false,
}) =>
    showDialog<void>(
      context: context,
      barrierColor: const Color(0x5C14181C),
      builder: (ctx) => Dialog(
        backgroundColor: C.paper,
        insetPadding: const EdgeInsets.symmetric(horizontal: 24, vertical: 24),
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(R.sheet)),
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              IconTile(icon,
                  bg: danger ? C.redTint : C.brandSoft,
                  color: danger ? C.red : C.brand,
                  size: 48,
                  iconSize: 24),
              const SizedBox(height: 14),
              Text(title,
                  style: T.sans(20, w: FontWeight.w700, ls: -0.3, h: 1.25)),
              const SizedBox(height: 6),
              Text(body, style: T.sans(15, c: C.muted, h: 1.45)),
              const SizedBox(height: 20),
              BigButton(action, danger: danger, onTap: () {
                Navigator.pop(ctx);
                onAction();
              }),
              const SizedBox(height: 4),
              Center(
                child: Tap(
                  onTap: () => Navigator.pop(ctx),
                  child: Padding(
                      padding: const EdgeInsets.symmetric(
                          vertical: 12, horizontal: 20),
                      child: Text('Cancel',
                          style: T.sans(15, w: FontWeight.w600))),
                ),
              ),
            ],
          ),
        ),
      ),
    );

/// A circular progress or score gauge with [child] in the middle (the percentage, the health score).
class ProgressRing extends StatelessWidget {
  const ProgressRing({
    super.key,
    required this.value,
    required this.size,
    this.stroke = 14,
    this.color = C.brand,
    this.track = const Color(0xFFE9E6E0),
    this.child,
  });
  final double value; // 0..1
  final double size;
  final double stroke;
  final Color color;
  final Color track;
  final Widget? child;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: size,
        height: size,
        child: CustomPaint(
          painter: _RingPainter(
              value.clamp(0.0, 1.0).toDouble(), stroke, color, track),
          child: Center(child: child),
        ),
      );
}

class _RingPainter extends CustomPainter {
  _RingPainter(this.value, this.stroke, this.color, this.track);
  final double value;
  final double stroke;
  final Color color;
  final Color track;

  @override
  void paint(Canvas canvas, Size s) {
    final rect = Rect.fromLTWH(
        stroke / 2, stroke / 2, s.width - stroke, s.height - stroke);
    final base = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;
    canvas.drawArc(rect, 0, 2 * pi, false, base..color = track);
    if (value > 0)
      canvas.drawArc(rect, -pi / 2, 2 * pi * value, false, base..color = color);
  }

  @override
  bool shouldRepaint(covariant _RingPainter old) =>
      old.value != value ||
      old.stroke != stroke ||
      old.color != color ||
      old.track != track;
}
