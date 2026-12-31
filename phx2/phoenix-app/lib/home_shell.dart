import 'package:flutter/material.dart';
import 'phoenix_theme.dart';

/// The vault and account stay mounted across layout changes.
class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key, required this.workspace, required this.status,
    required this.busy, required this.about, required this.ask,
    required this.time, required this.guide, required this.units,
  });

  final Widget workspace;
  final String status;
  final bool busy;
  final VoidCallback about, ask, time, guide, units;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  final workspaceKey = GlobalKey();
  bool english = false;

  Widget tool(IconData icon, String label, VoidCallback open,
      {bool primary = false, Key? key}) {
    final content = Row(children: [
      Icon(icon, color: primary ? null : PhoenixTheme.violet),
      const SizedBox(width: 12),
      Expanded(child: Text(label)),
      const SizedBox(width: 8),
      const Icon(Icons.arrow_forward, size: 18),
    ]);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: FilledButton(
        key: key,
        onPressed: open,
        style: FilledButton.styleFrom(
          backgroundColor: primary ? PhoenixTheme.cyan : PhoenixTheme.surface,
          foregroundColor: primary ? PhoenixTheme.background : PhoenixTheme.text,
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        ),
        child: content,
      ),
    );
  }

  Widget tools(BuildContext context) => Directionality(
    textDirection: english ? TextDirection.ltr : TextDirection.rtl,
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text(
        english ? 'Offline tools' : 'ابزارهای آفلاین',
        style: Theme.of(context).textTheme.headlineSmall?.copyWith(
          fontWeight: FontWeight.bold, color: PhoenixTheme.text),
      )),
      const SizedBox(height: 4),
      Text(english
          ? 'Private alpha · No account, internet or model needed here.'
          : 'آلفای خصوصی • بدون حساب، اینترنت یا مدل',
          style: const TextStyle(color: PhoenixTheme.muted)),
      const SizedBox(height: 16),
      tool(Icons.manage_search, english ? 'Offline question' : 'پرسش آفلاین / Offline',
          widget.ask, primary: true),
      tool(Icons.schedule, english ? 'Time calculator' : 'محاسبه زمان آفلاین',
          widget.time, key: const Key('time-action')),
      tool(Icons.menu_book_outlined, english ? 'Local guide' : 'راهنمای محلی', widget.guide),
      tool(Icons.straighten, english ? 'Unit conversion' : 'تبدیل واحد / Units', widget.units),
    ]),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const FittedBox(fit: BoxFit.scaleDown, child: Text('فونیکس | Phoenix')),
      actions: [
        IconButton(
          key: const Key('tool-language'),
          tooltip: english ? 'عنوان فارسی ابزارها' : 'Tool labels in English',
          icon: const Icon(Icons.translate),
          onPressed: () => setState(() => english = !english),
        ),
        IconButton(tooltip: 'درباره / About', icon: const Icon(Icons.info_outline),
            onPressed: widget.about),
      ],
      bottom: const PreferredSize(
        preferredSize: Size.fromHeight(3),
        child: SizedBox(height: 3, width: double.infinity,
          child: DecoratedBox(decoration: BoxDecoration(gradient: PhoenixTheme.brandGradient))),
      ),
    ),
    body: SafeArea(child: LayoutBuilder(builder: (context, constraints) {
      final width = constraints.maxWidth;
      final wide = width >= 960 && width >= MediaQuery.textScalerOf(context).scale(16) * 40;
      final desk = KeyedSubtree(key: workspaceKey, child: widget.workspace);
      final shortcuts = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        tools(context),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Semantics(liveRegion: true, child: Text(widget.status,
              key: const Key('status'), style: Theme.of(context).textTheme.titleMedium)),
        ),
        if (widget.busy) const LinearProgressIndicator(),
      ]);
      return Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: wide ? 1220 : 720),
          child: wide
              ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(flex: 2, child: SingleChildScrollView(
                    key: const Key('tool-rail'),
                    padding: const EdgeInsets.all(24), child: shortcuts)),
                  const VerticalDivider(width: 1, thickness: 1, color: PhoenixTheme.surface),
                  Expanded(flex: 3, child: SingleChildScrollView(
                    padding: const EdgeInsets.all(20), child: desk)),
                ])
              : SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [shortcuts, desk])),
        ),
      );
    })),
  );
}
