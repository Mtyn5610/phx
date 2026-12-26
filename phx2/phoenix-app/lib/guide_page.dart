import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

typedef GuideData = Map<String, dynamic>;

GuideData lookup(GuideData data, String text) {
  const letters = 'ء-غف-يپچژگکی';
  if (data['version'] != 1) return {'error': 'guide_unavailable'};
  if (text.length > 512 || utf8.encode(text).length > 512 ||
      RegExp('[^a-zA-Z$letters ؟?!.،,‌-]').hasMatch(text)) {
    return {'error': 'invalid_input'};
  }
  final normalized = text.toLowerCase().replaceAll('ي', 'ی').replaceAll('ك', 'ک');
  final words = RegExp('[a-z$letters]+').allMatches(normalized).map((m) => m[0]!).toSet();
  if (words.isEmpty) return {'error': 'invalid_input'};
  final remaining = words.difference((data['neutral'] as String).split(' ').toSet());
  final topics = (data['topics'] as List).cast<GuideData>();
  final matches = <GuideData>[];
  for (final item in topics) {
    final keys = (item['keys'] as String).split(' ');
    if (keys.any(words.contains)) matches.add(item);
    remaining.removeAll(keys);
  }
  if (matches.length == 1 && remaining.isEmpty) return matches.single;
  return {'error': 'clarify', 'options': matches.isEmpty ? topics : matches};
}

class GuidePage extends StatefulWidget {
  const GuidePage({super.key});
  @override
  State<GuidePage> createState() => _GuidePageState();
}

class _GuidePageState extends State<GuidePage> {
  late final asset = rootBundle.loadString('assets/guide_v1.json')
      .then((s) => jsonDecode(s) as GuideData);
  String question = '';
  GuideData? result;

  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: Scaffold(
      appBar: AppBar(title: const Text('راهنمای محلی')),
      body: FutureBuilder<GuideData>(
        future: asset,
        builder: (context, snapshot) {
          if (snapshot.hasError || (snapshot.hasData && snapshot.data!['version'] != 1)) {
            return const Center(child: Text('راهنما در دسترس نیست.'));
          }
          if (!snapshot.hasData) return const Center(child: CircularProgressIndicator());
          final data = snapshot.data!;
          final lang = question.isNotEmpty && !RegExp('[ء-غف-يپچژگکی]').hasMatch(question) ? 'en' : 'fa';
          final dir = lang == 'fa' ? TextDirection.rtl : TextDirection.ltr;
          final item = result;
          void submit() {
            FocusScope.of(context).unfocus();
            setState(() => result = lookup(data, question));
          }
          return Align(alignment: Alignment.topCenter, child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 620),
            child: ListView(padding: const EdgeInsets.all(20), children: [
              const Text('جست‌وجو در مستندات فونیکس • بدون مدل یا شبکه'),
              const Text('اطلاعات شخصی وارد نکنید.  •  No personal data'),
              const SizedBox(height: 16),
              TextField(textDirection: dir, autocorrect: false, enableSuggestions: false,
                enableIMEPersonalizedLearning: false, textInputAction: TextInputAction.search,
                decoration: const InputDecoration(hintText: 'حریم خصوصی؟  /  How do I start?'),
                onChanged: (v) => setState(() { question = v; result = null; }),
                onSubmitted: (_) => submit()),
              const SizedBox(height: 12),
              FilledButton(onPressed: submit, child: const Text('جست‌وجو / Search')),
              const SizedBox(height: 18),
              if (item?['error'] == 'invalid_input')
                const Text('فقط یک پرسش کوتاه با حروف فارسی یا انگلیسی وارد کنید. / Invalid input')
              else if (item == null || item['error'] == 'clarify') ...[
                Text(lang == 'fa' ? 'کدام موضوع را می‌خواهید؟' : 'Choose a topic', textDirection: dir),
                Wrap(spacing: 8, children: [
                  for (final topic in (item?['options'] ?? data['topics']) as List)
                    ActionChip(label: Text(topic[lang][0]),
                      onPressed: () => setState(() => result = topic as GuideData)),
                ]),
              ] else ...[
                Text(item[lang][0], textDirection: dir, style: Theme.of(context).textTheme.titleLarge),
                const SizedBox(height: 8),
                SelectableText(item[lang][1], textDirection: dir),
                const Divider(height: 32),
                const Text('منبع / Source'),
                SelectableText(item['path'], textDirection: TextDirection.ltr),
              ],
            ]),
          ));
        },
      ),
    ),
  );
}
