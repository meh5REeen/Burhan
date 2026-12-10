import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'screens/auth.dart';
import 'screens/splash.dart';
import 'state.dart';
import 'theme.dart';

/// Lets the app go to the log-in screen from outside any screen, e.g. when the server ends the session.
final appNavigator = GlobalKey<NavigatorState>();

/// Sends the user to log in, closing every open screen.
void showLogin({String? notice}) {
  appNavigator.currentState?.pushAndRemoveUntil(
    PageRouteBuilder(
      transitionDuration: const Duration(milliseconds: 300),
      pageBuilder: (_, __, ___) => LoginScreen(notice: notice),
      transitionsBuilder: (_, a, __, c) => FadeTransition(opacity: a, child: c),
    ),
    (_) => false,
  );
}

class BurhanApp extends StatelessWidget {
  const BurhanApp({super.key});

  static ColorFilter _contrast(double c) {
    final t = 255 * (1 - c) / 2;
    return ColorFilter.matrix(<double>[
      c, 0, 0, 0, t,
      0, c, 0, 0, t,
      0, 0, c, 0, t,
      0, 0, 0, 1, 0,
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return MaterialApp(
      title: 'BURHAN',
      navigatorKey: appNavigator,
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      builder: (context, child) {
        Widget app = MediaQuery(
          data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(s.textScale)),
          child: child ?? const SizedBox(),
        );
        if (s.highContrast) app = ColorFiltered(colorFilter: _contrast(1.3), child: app);
        return app;
      },
      home: const SplashScreen(),
    );
  }
}
