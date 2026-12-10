import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  Widget _label(String t) => Padding(
        padding: const EdgeInsets.only(top: 30, bottom: 14),
        child: Text(t, style: T.label(c: const Color(0xFF5A5652), s: 11)),
      );

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return SafeArea(
      bottom: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Settings', style: T.head(36)),
            const SizedBox(height: 14),
            if (s.user != null) ...[
              _label('ACCOUNT'),
              _account(s.user!.name, s.user!.email),
            ],
            _label('LANGUAGE'),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(child: Text('App language', style: T.sans(18.5, w: FontWeight.w600, ls: -0.3))),
                LangToggle(urdu: s.urdu, onChanged: s.setUrdu),
              ],
            ),
            const SizedBox(height: 18),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(child: Text('Text size', style: T.sans(18.5, w: FontWeight.w600, ls: -0.3))),
                Container(
                  padding: const EdgeInsets.all(4),
                  decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(14)),
                  child: Row(
                    children: [
                      for (var i = 0; i < 4; i++)
                        Tap(
                          onTap: () => s.setTextSize(i),
                          child: Container(
                            width: 42,
                            height: 42,
                            alignment: Alignment.center,
                            decoration: BoxDecoration(color: s.textSize == i ? C.ink : Colors.transparent, borderRadius: BorderRadius.circular(11)),
                            child: Text('A', style: T.sans(13.0 + i * 3.4, w: FontWeight.w800, c: s.textSize == i ? Colors.white : C.ink)),
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
            _label('ACCESSIBILITY'),
            _switchRow('Read findings aloud', null, s.readAloud, s.setReadAloud),
            const SizedBox(height: 22),
            _switchRow('High contrast', null, s.highContrast, s.setHighContrast),
            _label('DOCUMENTS'),
            _switchRow('Offline law library', '42 MB on this phone', s.offlineLaw, s.setOfflineLaw),
            const SizedBox(height: 22),
            Tap(
              onTap: () => _autoDelete(context, s),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Expanded(child: Text('Auto-delete', style: T.sans(18.5, w: FontWeight.w600, ls: -0.3))),
                  Row(children: [
                    Text(s.autoDeleteMonths == 0 ? 'Never' : '${s.autoDeleteMonths} months', style: T.sans(17, c: C.muted)),
                    const SizedBox(width: 6),
                    const Icon(Icons.chevron_right, size: 22, color: C.muted),
                  ]),
                ],
              ),
            ),
            _label('PRIVACY'),
            Tap(
              onTap: () => _deleteAll(context, s),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Expanded(child: Text('Delete all documents', style: T.sans(18.5, w: FontWeight.w700, c: C.red, ls: -0.3))),
                  const Icon(Icons.delete_outline, size: 24, color: C.red),
                ],
              ),
            ),
            const SizedBox(height: 22),
            Tap(
              onTap: () => _logOut(context, s),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Expanded(child: Text('Log out', style: T.sans(18.5, w: FontWeight.w600, ls: -0.3))),
                  const Icon(Icons.logout, size: 22, color: C.ink),
                ],
              ),
            ),
            const SizedBox(height: 56),
            Text('BURHAN gives legal information, not legal advice.', style: T.sans(13.5, c: C.muted)),
          ],
        ),
      ),
    );
  }

  Widget _switchRow(String title, String? sub, bool v, ValueChanged<bool> f) => Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: T.sans(18.5, w: FontWeight.w600, ls: -0.3)),
                if (sub != null) Text(sub, style: T.sans(14, c: C.muted)),
              ],
            ),
          ),
          const SizedBox(width: 12),
          PillSwitch(value: v, onChanged: f),
        ],
      );

  Widget _account(String name, String email) {
    final parts = name.trim().split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
    final initials = parts.isEmpty ? '?' : parts.take(2).map((p) => p[0].toUpperCase()).join();
    return Row(children: [
      Container(
        width: 46,
        height: 46,
        alignment: Alignment.center,
        decoration: const BoxDecoration(color: C.surface, shape: BoxShape.circle),
        child: Text(initials, style: T.sans(16, w: FontWeight.w700)),
      ),
      const SizedBox(width: 14),
      Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(name.isEmpty ? 'Your account' : name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(18.5, w: FontWeight.w600, ls: -0.3)),
          if (email.isNotEmpty) Text(email, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(14, c: C.muted)),
        ]),
      ),
    ]);
  }

  void _logOut(BuildContext context, AppState s) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: Colors.white,
        title: Text('Log out?', style: T.sans(18, w: FontWeight.w700)),
        content: Text('Your documents stay in your account. Log in again to see them.', style: T.sans(15, c: C.muted)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted))),
          TextButton(
            onPressed: () {
              Navigator.pop(ctx);
              s.logOut();
            },
            child: Text('Log out', style: T.sans(15, w: FontWeight.w700)),
          ),
        ],
      ),
    );
  }

  void _autoDelete(BuildContext context, AppState s) {
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: Colors.white,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(24))),
      builder: (ctx) => SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(24, 22, 24, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Auto-delete', style: T.head(24)),
              const SizedBox(height: 8),
              for (final m in const [3, 6, 12, 0])
                Tap(
                  onTap: () {
                    s.setAutoDelete(m);
                    Navigator.pop(ctx);
                  },
                  child: SizedBox(
                    height: 54,
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(child: Text(m == 0 ? 'Never' : '$m months', style: T.sans(18, w: s.autoDeleteMonths == m ? FontWeight.w700 : FontWeight.w400))),
                        if (s.autoDeleteMonths == m) const Icon(Icons.check, size: 22),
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

  void _deleteAll(BuildContext context, AppState s) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: Colors.white,
        title: Text('Delete all documents?', style: T.sans(18, w: FontWeight.w700)),
        content: Text('Every document in your account will be removed. This cannot be undone.', style: T.sans(15, c: C.muted)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text('Cancel', style: T.sans(15, w: FontWeight.w600, c: C.muted))),
          TextButton(
            onPressed: () {
              Navigator.pop(ctx);
              s.removeAll();
            },
            child: Text('Delete all', style: T.sans(15, w: FontWeight.w700, c: C.red)),
          ),
        ],
      ),
    );
  }
}
