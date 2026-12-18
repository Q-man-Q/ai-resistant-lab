import test from 'node:test';
import assert from 'node:assert';
import { generateTrace } from '../src/engine/tracer.js';

test('nested loops and string operations', () => {
  const code = `
pattern = ""
for i in range(2):
    for j in range(2):
        pattern = pattern + "*"
`;
  const result = generateTrace(code);
  const lastStep = result.steps[result.steps.length - 1];
  assert.strictEqual(lastStep.memory['pattern'].value, '"****"');
});

test('string multiplication and boolean logic', () => {
  const code = `
ha = "ha" * 3
flag = not (5 < 3)
`;
  const result = generateTrace(code);
  const lastStep = result.steps[result.steps.length - 1];
  assert.strictEqual(lastStep.memory['ha'].value, '"hahaha"');
  assert.strictEqual(lastStep.memory['flag'].value, 'True');
});

test('list index access and calculation', () => {
  const code = `
nums = [10, 25, 5]
sum_val = nums[0] + nums[1]
diff = nums[1] - nums[2]
`;
  const result = generateTrace(code);
  const lastStep = result.steps[result.steps.length - 1];
  assert.strictEqual(lastStep.memory['sum_val'].value, '35');
  assert.strictEqual(lastStep.memory['diff'].value, '20');
});

test('strict TypeError on string subtraction (Python semantics)', () => {
  const code = `
a = input()
b = input()
age = a - b
`;
  const result = generateTrace(code, { inputs: ['2026', '2008'] });
  const errStep = result.steps.find(s => s.action === 'ERROR');
  assert.ok(errStep, 'Expected ERROR step for str - str');
  assert.match(errStep.message, /TypeError/);
});

test('for-else executes else only when loop completes without break', () => {
  const codeNoBreak = `
res = ""
for x in [1, 1, 1]:
    if x == 0:
        res = "bad"
        break
else:
    res = "ok"
`;
  const r1 = generateTrace(codeNoBreak);
  assert.strictEqual(r1.steps[r1.steps.length - 1].memory['res'].value, '"ok"');

  const codeWithBreak = `
res = ""
for x in [1, 0, 1]:
    if x == 0:
        res = "bad"
        break
else:
    res = "ok"
`;
  const r2 = generateTrace(codeWithBreak);
  assert.strictEqual(r2.steps[r2.steps.length - 1].memory['res'].value, '"bad"');
});

test('chained comparisons and not in operator', () => {
  const code = `
x = 10
in_range = 7 <= x <= 11
bad_chain = 5 < 3 < 2
missing = "К" not in "АЕЁИОУЫЭЮЯ"
`;
  const result = generateTrace(code);
  const mem = result.steps[result.steps.length - 1].memory;
  assert.strictEqual(mem['in_range'].value, 'True');
  assert.strictEqual(mem['bad_chain'].value, 'False');
  assert.strictEqual(mem['missing'].value, 'True');
});

test('f-string interpolation and negative modulo', () => {
  const code = `
s = 12
msg = f"Сумма: {s}"
rem = -7 % 3
`;
  const result = generateTrace(code);
  const mem = result.steps[result.steps.length - 1].memory;
  assert.strictEqual(mem['msg'].value, '"Сумма: 12"');
  assert.strictEqual(mem['rem'].value, '2');
});

test('negative subscript assignment and isolated memory snapshots', () => {
  const code = `
a = [1, 2, 3]
a[-1] = 99
`;
  const result = generateTrace(code);
  const firstAssign = result.steps.find(s => s.action === 'ASSIGN' && s.changedVar === 'a');
  const lastStep = result.steps[result.steps.length - 1];
  assert.deepStrictEqual(firstAssign.memory['a'].rawValue, [1, 2, 3]);
  assert.deepStrictEqual(lastStep.memory['a'].rawValue, [1, 2, 99]);
});

test('unsupported constructs report clear errors instead of wrong traces', () => {
  assert.throws(() => generateTrace('import math'), /не поддерживается/);
  assert.throws(() => generateTrace('x = [i for i in range(5)]'), /не поддерживаются/);
});
