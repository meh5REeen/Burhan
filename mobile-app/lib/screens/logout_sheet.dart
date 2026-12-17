import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';

/// Asks before logging out. Log out clears this phone's session and shows the log-in screen again.
void showLogOutSheet(BuildContext context) {
  final s = context.read<AppState>();
  final user = s.user;
  final name = (user?.name ?? '').trim();
  final initials = name.isEmpty
      ? '?'
      : name.split(RegExp(r'\s+')).where((p) => p.isNotEmpty).take(2).map((p) => p[0].toUpperCase()).join();

  showAppSheet<void>(
    context,
    builder: (ctx) => Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(children: [
          Container(
            width: 48,
            height: 48,
            alignment: Alignment.center,
            decoration: const BoxDecoration(color: C.brandSoft, shape: BoxShape.circle),
            child: Text(initials, style: T.sans(17, w: FontWeight.w700, c: C.brand)),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(name.isEmpty ? 'Your account' : name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700)),
              if ((user?.email ?? '').isNotEmpty)
                Text(user!.email, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, c: C.muted)),
            ]),
          ),
        ]),
        const SizedBox(height: 20),
        Text('Log out?', style: T.sans(20, w: FontWeight.w700)),
        const SizedBox(height: 6),
        Text('Your documents stay in your account. Log in again to see them.', style: T.sans(14, c: C.muted, h: 1.45)),
        const SizedBox(height: 20),
        BigButton('Log out', onTap: () {
          Navigator.of(ctx).pop();
          s.logOut();
        }),
        const SizedBox(height: 8),
        BigButton('Cancel', light: true, onTap: () => Navigator.of(ctx).pop()),
      ],
    ),
  );
}
