import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'unit_skill.dart';

class UnitPage extends StatefulWidget {
  const UnitPage({super.key});
  @override
  State<UnitPage> createState() => _UnitPageState();
}

class _UnitPageState extends State<UnitPage> {
  final input = TextEditingController();
  final table = rootBundle.loadString('assets/units_v1.json', cache: false).then(UnitTable.new);
  String? result;
  bool invalid = false;

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: Scaffold(
      appBar: AppBar(title: const Text('تبدیل واحد / Units')),
      body: FutureBuilder<UnitTable>(future: table, builder: (context, snapshot) {
        if (snapshot.hasError) return const Text('جدول واحدها در دسترس نیست / Missing units');
        if (!snapshot.hasData) return const LinearProgressIndicator();
        void submit() => setState(() {
          result = snapshot.requireData.convert(input.text);
          invalid = result == null;
        });
        return ListView(padding: const EdgeInsets.all(16), children: [
          const Text('محاسبه قطعی • آفلاین / Offline calculation'),
          const Text('۲٫۵ کیلومتر به متر'),
          const Text('32 F to C', textDirection: TextDirection.ltr),
          TextField(controller: input, textDirection: TextDirection.ltr,
            decoration: const InputDecoration(labelText: 'مقدار و واحدها / Value and units'),
            autocorrect: false, enableSuggestions: false, enableIMEPersonalizedLearning: false,
            onSubmitted: (_) => submit(),
            onChanged: (_) => setState(() { result = null; invalid = false; })),
          FilledButton(onPressed: submit, child: const Text('تبدیل / Convert')),
          Semantics(liveRegion: true, child: invalid
              ? const Text('عدد، واحدها یا محدوده را بررسی کنید / Invalid conversion')
              : Text(result ?? '', textDirection: TextDirection.ltr)),
          const Text('حداکثر ۶ رقم اعشار / Up to 6 decimal places'),
          const Text('mm cm m km in ft mi\ng kg lb\ns min h day\nC F K',
              textDirection: TextDirection.ltr),
        ]);
      }),
    ),
  );
}
