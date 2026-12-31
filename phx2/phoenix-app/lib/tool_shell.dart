import 'package:flutter/material.dart';
import 'phoenix_theme.dart';

class ToolShell extends StatelessWidget {
  const ToolShell({super.key, required this.title, required this.icon, required this.body});
  final String title;
  final IconData icon;
  final Widget body;

  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: Scaffold(
      appBar: AppBar(
        title: const FittedBox(fit: BoxFit.scaleDown, child: Text('Phoenix')),
        bottom: const PreferredSize(
          preferredSize: Size.fromHeight(3),
          child: SizedBox(height: 3, width: double.infinity,
            child: DecoratedBox(decoration: BoxDecoration(gradient: PhoenixTheme.brandGradient))),
        ),
      ),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 680),
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(16, 20, 16, 32),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Row(children: [
                  Icon(icon, color: PhoenixTheme.violet, size: 28),
                  const SizedBox(width: 12),
                  Expanded(child: Semantics(header: true, child: Text(title,
                      style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                          fontWeight: FontWeight.bold)))),
                ]),
                const SizedBox(height: 12),
                body,
              ]),
            ),
          ),
        ),
      ),
    ),
  );
}

class ToolLoading extends StatelessWidget {
  const ToolLoading({super.key});

  @override
  Widget build(BuildContext context) => const Column(children: [
    LinearProgressIndicator(),
    SizedBox(height: 12),
    Text('در حال خواندن منابع محلی…'),
  ]);
}

class ToolResult extends StatelessWidget {
  const ToolResult({super.key, required this.children, this.error = false});
  final List<Widget> children;
  final bool error;

  @override
  Widget build(BuildContext context) {
    final color = error ? Theme.of(context).colorScheme.error : PhoenixTheme.cyan;
    return Semantics(
      liveRegion: true,
      container: true,
      explicitChildNodes: true,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 16),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: PhoenixTheme.surface,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: color),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Semantics(container: true, header: true, child: Text(
            error ? 'نیاز به بررسی' : 'نتیجه',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(color: color),
          )),
          const SizedBox(height: 8),
          ...children,
        ]),
      ),
    );
  }
}
