import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'tool_shell.dart';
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
  Widget build(BuildContext context) => ToolShell(
    title: 'تبدیل واحد / Units',
    icon: Icons.straighten,
    body: FutureBuilder<UnitTable>(future: table, builder: (context, snapshot) {
      if (snapshot.hasError) return const ToolResult(error: true, children: [Text('جدول واحدها در دسترس نیست / Missing units')]);
      if (!snapshot.hasData) return const ToolLoading();
      void submit() {
        FocusScope.of(context).unfocus();
        setState(() {
          result = snapshot.requireData.convert(input.text);
          invalid = result == null;
        });
      }
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('محاسبه قطعی • آفلاین / Offline calculation'),
        const SizedBox(height: 12),
        const Text('۲٫۵ کیلومتر به متر'),
        const Text('32 F to C', textDirection: TextDirection.ltr),
        const SizedBox(height: 12),
        TextField(controller: input,
          textDirection: RegExp('[ء-غف-يپچژگکی]').hasMatch(input.text)
              ? TextDirection.rtl : TextDirection.ltr,
          decoration: const InputDecoration(labelText: 'مقدار و واحدها / Value and units'),
          autocorrect: false, enableSuggestions: false, enableIMEPersonalizedLearning: false,
          onSubmitted: (_) => submit(),
          onChanged: (_) => setState(() { result = null; invalid = false; })),
        const SizedBox(height: 12),
        FilledButton(onPressed: submit, child: const Text('تبدیل / Convert')),
        if (invalid || result != null) ToolResult(error: invalid, children: [
          invalid
            ? const Text('عدد، واحدها یا محدوده را بررسی کنید / Invalid conversion')
            : Text(result!, textDirection: TextDirection.ltr,
                style: Theme.of(context).textTheme.headlineSmall),
        ]),
        const Divider(height: 32),
        const Text('حداکثر ۶ رقم اعشار / Up to 6 decimal places'),
        const Text('mm cm m km in ft mi\ng kg lb\ns min h day\nC F K',
            textDirection: TextDirection.ltr),
      ]);
    }),
  );
}
