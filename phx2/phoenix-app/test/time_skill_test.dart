import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/time_skill.dart';

void main() {
  test('shared Python client contract', () {
    final cases = jsonDecode(File('test/time_cases.json').readAsStringSync()) as List;
    for (final row in cases) {
      final mode = TimeMode.values.byName(row[0]);
      final expected = row[2] == null
          ? {'source': 'unavailable', 'answer': null, 'error': row[3],
             if (row.length > 4) 'row': row[4]}
          : {'source': 'deterministic', 'answer': row[2],
             'skill': mode == TimeMode.work ? 'workday' : 'duration',
             if (mode == TimeMode.work) 'rows': row[3]};
      expect(calculateTime(row[1], mode), expected, reason: row.toString());
    }
  });

  test('UTF-8 byte, line and operand limits reject instead of truncating', () {
    expect(calculateTime('0:01\n' * 32, TimeMode.work)['answer'], '0:32');
    expect(calculateTime('0:01\n' * 33, TimeMode.work)['error'], 'row_count');
    expect(calculateTime('۱' * 2049, TimeMode.work)['error'], 'input_too_large');
    expect(calculateTime(' ' * 508 + '1:00', TimeMode.sum)['answer'], '1:00');
    expect(calculateTime(' ' * 509 + '1:00', TimeMode.sum)['error'], 'invalid_duration');
    expect(calculateTime('0:01+' * 32 + '0:01', TimeMode.sum)['error'], 'invalid_duration');
  });
}
