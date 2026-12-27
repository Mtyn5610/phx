import 'package:flutter/material.dart';

// Replaced only in the verified native CI checkout before compilation.
const sourceRevision = '';
const development = 'نسخهٔ توسعه با شناسهٔ نامشخص / Unknown development build';

String displayRevision(String value) =>
    value.length == 40 && RegExp(r'^[0-9a-f]{40}$').hasMatch(value) &&
    value != '0' * 40 ? value : development;

class BuildIdentity extends StatelessWidget {
  const BuildIdentity({super.key});

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('دربارهٔ فونیکس / About'),
    scrollable: true,
    content: Column(mainAxisSize: MainAxisSize.min, children: [
      const Text('آلفای خصوصی • شناسهٔ منبع / Git commit'),
      SelectableText(displayRevision(sourceRevision), textDirection: TextDirection.ltr),
    ]),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('بستن / Close')),
    ],
  );
}
