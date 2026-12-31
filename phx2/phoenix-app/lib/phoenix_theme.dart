import 'package:flutter/material.dart';

/// Phoenix visual system: colors inspired by the owner's phoenix artwork.
/// Original artwork is not uploaded or embedded in this development build.
abstract final class PhoenixTheme {
  static const background = Color(0xff0B1020);
  static const surface = Color(0xff151D33);
  static const input = Color(0xff10182A);
  static const cyan = Color(0xff72E3EB);
  static const magenta = Color(0xffF36CBF);
  static const violet = Color(0xffB29BFA);
  static const text = Color(0xffEFF3FA);
  static const muted = Color(0xffB6C2D8);
  static const outline = Color(0xff65728D);
  static const brandGradient = LinearGradient(
    colors: [cyan, violet, magenta],
    begin: Alignment.centerLeft,
    end: Alignment.centerRight,
  );

  static ThemeData get dark {
    final scheme = ColorScheme.fromSeed(
      seedColor: violet,
      brightness: Brightness.dark,
    ).copyWith(
      primary: cyan,
      onPrimary: const Color(0xff08232A),
      secondary: magenta,
      onSecondary: const Color(0xff340923),
      tertiary: violet,
      onTertiary: const Color(0xff241640),
      surface: surface,
      onSurface: text,
      onSurfaceVariant: muted,
      outline: outline,
    );
    return ThemeData(
      colorScheme: scheme,
      useMaterial3: true,
      scaffoldBackgroundColor: background,
      appBarTheme: const AppBarTheme(
        backgroundColor: background,
        foregroundColor: text,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: input,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
      dividerColor: outline,
    );
  }
}
