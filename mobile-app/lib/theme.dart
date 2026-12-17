import 'package:flutter/cupertino.dart' show CupertinoPageTransitionsBuilder;
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

/// Soft Civic palette: mint page background, white cards, deep-green brand,
/// emerald / amber / coral for safe / attention / risk.
class C {
  static const bg = Color(0xFFF4FAF6); // page background
  static const ink = Color(0xFF1E2328);
  static const paper = Color(0xFFFFFFFF); // cards
  static const surface = Color(0xFFEFEDE8); // soft fill (inactive tiles, segmented-control track)
  static const muted = Color(0xFF6A7078);
  static const faint = Color(0xFFA9AEB4);
  static const line = Color(0xFFE6E3DD);

  static const brand = Color(0xFF14524A);
  static const brandSoft = Color(0xFFE3EFEC);

  static const green = Color(0xFF1F7A6B); // safe
  static const greenTint = Color(0xFFE2F1EC);
  static const safe = Color(0xFF1F7A6B);
  static const amber = Color(0xFFA8670F); // attention
  static const amberTint = Color(0xFFFBEFD9);
  static const red = Color(0xFFB84A3A); // risk
  static const redTint = Color(0xFFFBE6E1);
  static const redInk = Color(0xFF8A3426); // text on redTint

  static const dark = Color(0xFF121416); // camera screens
  static const darkField = Color(0xFF2A2C2E);
  static const tabText = Color(0xFF4A4F55);
  static const switchOff = Color(0xFFD9D6CF);
}

/// Corner radii.
class R {
  static const lg = 20.0; // cards
  static const md = 16.0; // list rows, tiles
  static const sm = 12.0; // inputs, banners
  static const sheet = 28.0; // bottom sheets and dialogs
}

/// Shadows kept very light; the design relies on tinted cards, not elevation.
class Shadows {
  static final soft = [
    BoxShadow(color: const Color(0xFF1E2328).withOpacity(0.05), blurRadius: 12, offset: const Offset(0, 2)),
  ];
  static final nav = [
    BoxShadow(color: const Color(0xFF1E2328).withOpacity(0.06), blurRadius: 20, offset: const Offset(0, -6)),
  ];
  static final pop = [
    BoxShadow(color: Colors.black.withOpacity(0.08), blurRadius: 4, offset: const Offset(0, 1)),
  ];
}

class T {
  /// Widget tests set this so text uses the built-in test font instead of downloading Google Fonts.
  static bool offlineFonts = false;

  static TextStyle _plain(double s, FontWeight w, Color c, double? ls, double? h) =>
      TextStyle(fontFamily: 'Roboto', fontSize: s, fontWeight: w, color: c, letterSpacing: ls, height: h);

  static TextStyle sans(double s,
          {FontWeight w = FontWeight.w400, Color c = C.ink, double? ls, double? h}) =>
      offlineFonts
          ? _plain(s, w, c, ls, h)
          : GoogleFonts.plusJakartaSans(fontSize: s, fontWeight: w, color: c, letterSpacing: ls, height: h);

  static TextStyle head(double s, {Color c = C.ink, FontWeight w = FontWeight.w800}) =>
      sans(s, w: w, c: c, ls: -s * 0.025, h: 1.15);

  /// Small section caption, e.g. "WHAT IT MEANS". Callers pass the text in the case they want.
  static TextStyle label({Color c = C.muted, double s = 12}) =>
      sans(s, w: FontWeight.w700, c: c, ls: 0.2);

  /// Document text (the original wording of a clause).
  static TextStyle serif(double s,
          {Color c = C.ink, double h = 1.6, FontWeight w = FontWeight.w400}) =>
      offlineFonts
          ? _plain(s, w, c, null, h)
          : GoogleFonts.notoSerif(fontSize: s, color: c, height: h, fontWeight: w);

  static TextStyle urdu(double s,
          {Color c = C.ink, FontWeight w = FontWeight.w400, double h = 2.0}) =>
      offlineFonts
          ? _plain(s, w, c, null, h)
          : GoogleFonts.notoNastaliqUrdu(fontSize: s, color: c, fontWeight: w, height: h);
}

ThemeData buildTheme() {
  return ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: C.bg,
    colorScheme: ColorScheme.fromSeed(seedColor: C.brand, brightness: Brightness.light).copyWith(
      primary: C.brand,
      surface: C.paper,
    ),
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
    textSelectionTheme: const TextSelectionThemeData(cursorColor: C.brand, selectionHandleColor: C.brand),
    pageTransitionsTheme: const PageTransitionsTheme(builders: {
      TargetPlatform.android: CupertinoPageTransitionsBuilder(),
      TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
    }),
  );
}
