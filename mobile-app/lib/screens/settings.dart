import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  Widget _label(String t) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 22, 0, 8),
        child: Text(t, style: T.label()),
      );

  /// A white card holding rows separated by hairlines.
  Widget _group(List<Widget> rows) => AppCard(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        radius: R.lg,
        child: Column(
          children: [
            for (var i = 0; i < rows.length; i++) ...[
              if (i > 0) const Divider(height: 1, thickness: 1, color: C.line),
              rows[i],
            ],
          ],
        ),
      );

  Widget _row(String title, {String? sub, Widget? trailing, VoidCallback? onTap, Color? color, FontWeight w = FontWeight.w600}) => Tap(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 56),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(title, style: T.sans(15, w: w, c: color ?? C.ink)),
                      if (sub != null) Text(sub, style: T.sans(13, c: C.muted)),
                    ],
                  ),
                ),
                if (trailing != null) ...[const SizedBox(width: 12), trailing],
              ],
            ),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return SafeArea(
      bottom: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Settings', style: T.head(28)),
            const SizedBox(height: 16),
            if (s.user != null) _account(s.user!.name, s.user!.email),
            _label('Language'),
            _group([
              _row('App language', trailing: LangToggle(urdu: s.urdu, onChanged: s.setUrdu)),
              _row('Text size', trailing: _textSize(s)),
            ]),
            _label('Accessibility'),
            _group([
              _row('Read findings aloud', trailing: PillSwitch(value: s.readAloud, onChanged: s.setReadAloud)),
              _row('High contrast', trailing: PillSwitch(value: s.highContrast, onChanged: s.setHighContrast)),
            ]),
            _label('Documents and privacy'),
            _group([
              _row('Offline law library', sub: '42 MB on this phone', trailing: PillSwitch(value: s.offlineLaw, onChanged: s.setOfflineLaw)),
              _row(
                'Auto-delete',
                onTap: () => _autoDelete(context, s),
                trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                  Text(s.autoDeleteMonths == 0 ? 'Never' : '${s.autoDeleteMonths} months', style: T.sans(14, c: C.muted)),
                  const Icon(Icons.chevron_right_rounded, size: 22, color: C.faint),
                ]),
              ),
              _row('Delete all documents',
                  color: C.red, w: FontWeight.w700, onTap: () => _deleteAll(context, s), trailing: const Icon(Icons.delete_rounded, size: 22, color: C.red)),
              _row('Log out', onTap: () => _logOut(context, s), trailing: const Icon(Icons.logout_rounded, size: 22, color: C.ink)),
            ]),
            const SizedBox(height: 22),
            Center(child: Text('BURHAN gives legal information, not legal advice.', textAlign: TextAlign.center, style: T.sans(12.5, c: C.muted))),
          ],
        ),
      ),
    );
  }

  Widget _textSize(AppState s) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < 4; i++)
            Tap(
              onTap: () => s.setTextSize(i),
              child: Container(
                width: 36,
                height: 40,
                alignment: Alignment.center,
                child: Text('A', style: T.sans(12.0 + i * 3.0, w: FontWeight.w800, c: s.textSize == i ? C.brand : C.faint)),
              ),
            ),
        ],
      );

  Widget _account(String name, String email) {
    final parts = name.trim().split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
    final initials = parts.isEmpty ? '?' : parts.take(2).map((p) => p[0].toUpperCase()).join();
    return AppCard(
      padding: const EdgeInsets.all(16),
      child: Row(children: [
        Container(
          width: 44,
          height: 44,
          alignment: Alignment.center,
          decoration: const BoxDecoration(color: C.brandSoft, shape: BoxShape.circle),
          child: Text(initials, style: T.sans(15, w: FontWeight.w800, c: C.brand)),
        ),
        const SizedBox(width: 14),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(name.isEmpty ? 'Your account' : name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700)),
            if (email.isNotEmpty) Text(email, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, c: C.muted)),
          ]),
        ),
      ]),
    );
  }

  void _logOut(BuildContext context, AppState s) => showAppDialog(
        context,
        icon: Icons.logout_rounded,
        title: 'Log out?',
        body: 'Your documents stay in your account. Log in again to see them.',
        action: 'Log out',
        onAction: s.logOut,
      );

  void _deleteAll(BuildContext context, AppState s) => showAppDialog(
        context,
        icon: Icons.delete_forever_rounded,
        title: 'Delete all documents?',
        body: 'Every document in your account will be removed. This cannot be undone.',
        action: 'Delete all',
        danger: true,
        onAction: s.removeAll,
      );

  void _autoDelete(BuildContext context, AppState s) {
    showAppSheet<void>(
      context,
      builder: (ctx) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Auto-delete documents', style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
          const SizedBox(height: 2),
          Text('Older documents are removed automatically.', style: T.sans(13, c: C.muted)),
          const SizedBox(height: 14),
          AppCard(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Column(
              children: [
                for (final (i, m) in const [3, 6, 12, 0].indexed) ...[
                  if (i > 0) const Divider(height: 1, thickness: 1, color: C.line),
                  Tap(
                    onTap: () {
                      s.setAutoDelete(m);
                      Navigator.pop(ctx);
                    },
                    child: SizedBox(
                      height: 54,
                      child: Row(
                        children: [
                          Expanded(child: Text(m == 0 ? 'Never' : 'After $m months', style: T.sans(15, w: s.autoDeleteMonths == m ? FontWeight.w700 : FontWeight.w400))),
                          Icon(
                            s.autoDeleteMonths == m ? Icons.radio_button_checked_rounded : Icons.radio_button_unchecked_rounded,
                            color: s.autoDeleteMonths == m ? C.brand : C.faint,
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}
