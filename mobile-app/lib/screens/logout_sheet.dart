import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../state.dart';
import '../theme.dart';

/// Asks before logging out. Log out clears this phone's session and shows the log-in screen again.
void showLogOutSheet(BuildContext context) {
  final s = context.read<AppState>();
  final user = s.user;
  final name = (user?.name ?? '').trim();
  final initials = name.isEmpty
      ? '?'
      : name.split(RegExp(r'\s+')).where((p) => p.isNotEmpty).take(2).map((p) => p[0].toUpperCase()).join();

  showModalBottomSheet<void>(
    context: context,
    backgroundColor: Colors.white,
    showDragHandle: true,
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    builder: (ctx) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 4, 24, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              Container(
                width: 44,
                height: 44,
                alignment: Alignment.center,
                decoration: const BoxDecoration(color: C.surface, shape: BoxShape.circle),
                child: Text(initials, style: T.sans(16, w: FontWeight.w700)),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(name.isEmpty ? 'Your account' : name,
                      maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w600)),
                  if ((user?.email ?? '').isNotEmpty)
                    Text(user!.email, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(13, c: C.muted)),
                ]),
              ),
            ]),
            const SizedBox(height: 18),
            Text('Log out?', style: T.sans(18, w: FontWeight.w700)),
            const SizedBox(height: 6),
            Text('Your documents stay in your account. Log in again to see them.',
                style: T.sans(13.5, c: C.muted, h: 1.4)),
            const SizedBox(height: 18),
            SizedBox(
              width: double.infinity,
              height: 50,
              child: FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: C.ink,
                  foregroundColor: Colors.white,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
                onPressed: () {
                  Navigator.of(ctx).pop();
                  s.logOut();
                },
                child: Text('Log out', style: T.sans(15, w: FontWeight.w600, c: Colors.white)),
              ),
            ),
            const SizedBox(height: 8),
            SizedBox(
              width: double.infinity,
              height: 50,
              child: TextButton(
                style: TextButton.styleFrom(
                  backgroundColor: const Color(0xFFF4F3EF),
                  foregroundColor: C.ink,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
                onPressed: () => Navigator.of(ctx).pop(),
                child: Text('Cancel', style: T.sans(15, w: FontWeight.w600)),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
