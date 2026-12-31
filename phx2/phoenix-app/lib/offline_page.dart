import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'tool_shell.dart';
import 'guide_page.dart';
import 'time_skill.dart';
import 'unit_skill.dart';

class OfflineRouter {
  final UnitTable units;
  final GuideData guide;
  OfflineRouter(this.units, this.guide);

  static Future<OfflineRouter> load() async => OfflineRouter(
    UnitTable(await rootBundle.loadString('assets/units_v1.json')),
    jsonDecode(await rootBundle.loadString('assets/guide_v1.json')) as GuideData,
  );

  TimeResult route(String raw) {
    if (raw.length > 4096 || utf8.encode(raw).length > 4096) {
      return {'error': 'input_too_large'};
    }
    var text = raw.replaceFirst(RegExp(r'^\uFEFF'), '').replaceAll('\r\n', '\n');
    if (text.endsWith('\n')) text = text.substring(0, text.length - 1);
    text = text.replaceAll(RegExp(r'^ +| +$'), '');
    final prefix = RegExp(r'^(work|workday|کارکرد|convert|تبدیل|guide|راهنما) *: *',
        caseSensitive: false).firstMatch(text);
    final mode = prefix?[1]?.toLowerCase() ?? '';
    final body = text.substring(prefix?.end ?? 0);
    const clarify = {'error': 'clarify'};
    if (body.isEmpty || body.endsWith('\n') || body.contains('\uFEFF')) return clarify;
    if (const ['work', 'workday', 'کارکرد'].contains(mode) ||
        (mode.isEmpty && startsWithShift(body))) {
      return calculateTime(body, TimeMode.work);
    }
    if (const ['guide', 'راهنما'].contains(mode) ||
        (mode.isEmpty && RegExp(r'(?:^| )(?:phoenix|فونیکس)(?: |[?؟]|$)',
            caseSensitive: false).hasMatch(body))) {
      final topic = lookup(guide, body);
      if (topic['error'] != null) return clarify;
      final lang = RegExp('[ء-غف-يپچژگکی]').hasMatch(body) ? 'fa' : 'en';
      return {'source': 'local_guide', 'skill': 'guide',
        'answer': topic[lang][1], 'path': topic['path']};
    }
    final answer = units.convert(body);
    if (answer == null) return mode.isEmpty ? clarify : {'error': 'invalid_conversion'};
    return {'source': 'deterministic', 'skill': 'units', 'answer': answer};
  }
}

class OfflinePage extends StatefulWidget {
  const OfflinePage({super.key});
  @override
  State<OfflinePage> createState() => _OfflinePageState();
}

class _OfflinePageState extends State<OfflinePage> {
  final router = OfflineRouter.load();
  final input = TextEditingController();
  TimeResult? result;

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  String describe(TimeResult item) {
    switch (item['skill']) {
      case 'workday': return 'محاسبه قطعی • کارکرد / Workday';
      case 'units': return 'محاسبه قطعی • تبدیل / Units';
      case 'guide': return 'راهنمای محلی / Local guide';
      default:
        if (item['row'] != null) return 'سطر نامعتبر / Invalid row ${item['row']}';
        if (item['error'] == 'invalid_conversion') return 'تبدیل نامعتبر / Invalid conversion';
        if (item['error'] == 'input_too_large') return 'ورودی طولانی / Input too long';
        return 'یک درخواست مطابق نمونه‌ها بنویسید / Try one example below';
    }
  }

  @override
  Widget build(BuildContext context) => ToolShell(
    title: 'پرسش آفلاین / Offline',
    icon: Icons.manage_search,
    body: FutureBuilder<OfflineRouter>(future: router, builder: (context, snap) {
      if (snap.hasError) return const ToolResult(error: true, children: [Text('منابع محلی در دسترس نیست / Missing assets')]);
      if (!snap.hasData) return const ToolLoading();
      final item = result;
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('فقط کارکرد، تبدیل و راهنمای فونیکس • بدون مدل یا سرور'),
        const SizedBox(height: 16),
        TextField(controller: input, minLines: 2, maxLines: 5,
          enableSuggestions: false, autocorrect: false, enableIMEPersonalizedLearning: false,
          decoration: const InputDecoration(labelText: 'یک درخواست / One request'),
          onChanged: (_) => setState(() => result = null)),
        const SizedBox(height: 12),
        FilledButton(onPressed: () {
          FocusScope.of(context).unfocus();
          setState(() => result = snap.requireData.route(input.text));
        },
            child: const Text('بررسی / Check')),
        if (item != null) ToolResult(error: item['error'] != null, children: [
          Text(describe(item)),
          if (item['answer'] != null) Text(item['answer'] as String,
            textDirection: item['skill'] == 'guide' ? null : TextDirection.ltr),
          if (item['path'] != null) Text(item['path'] as String, textDirection: TextDirection.ltr),
        ]),
        const Divider(height: 32),
        Text('نمونه‌ها / Examples', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        const Text('work: 08:30-12:00\n13:00-17:15', textDirection: TextDirection.ltr),
        const Text('۲ کیلومتر به متر'),
        const Text('راهنما: حریم خصوصی'),
        const Text('guide: workday', textDirection: TextDirection.ltr),
      ]);
    }),
  );
}
