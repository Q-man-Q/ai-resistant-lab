#!/usr/bin/env python3
"""
Автоматическая сверка пошаговых трасс интерпретатора AI-Resistant Informatics Lab (tracer.js)
с эталонным интерпретатором CPython (sys.settrace) на корпусе всех 7 рабочих листов.
"""

import contextlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parent.parent
WS_PATH = LAB_DIR / "src" / "data" / "defaultWorksheets.json"


def parse_ws1_inputs(inp_str: str) -> list[str]:
    return re.findall(r"=\s*([-+]?\d+)", inp_str)


def build_corpus() -> list[dict]:
    data = json.loads(WS_PATH.read_text(encoding="utf-8"))
    cases = []

    for ws in data:
        for t in ws["tasks"]:
            wid, tid = ws["id"], t["taskNumber"]
            if t.get("code"):
                if t.get("traceTests"):
                    for tt in t["traceTests"]:
                        inps = parse_ws1_inputs(tt["inputs"]) if isinstance(tt.get("inputs"), str) else (t.get("defaultInputs") or [])
                        cases.append({
                            "name": f"WS{wid}.T{tid}.code (тест {tt['testNum']}: {tt['inputs']})",
                            "code": t["code"],
                            "inputs": inps,
                            "expect_unsupported": False,
                        })
                else:
                    cases.append({
                        "name": f"WS{wid}.T{tid}.code",
                        "code": t["code"],
                        "inputs": t.get("defaultInputs") or [],
                        "expect_unsupported": False,
                    })
            if t.get("buggyCode"):
                cases.append({
                    "name": f"WS{wid}.T{tid}.buggyCode",
                    "code": t["buggyCode"],
                    "inputs": t.get("defaultInputs") or [],
                    "expect_unsupported": False,
                })
            if t.get("fixedCodeTemplate"):
                cases.append({
                    "name": f"WS{wid}.T{tid}.fixedCodeTemplate",
                    "code": t["fixedCodeTemplate"],
                    "inputs": t.get("defaultInputs") or [],
                    "expect_unsupported": False,
                })
            if t.get("aiOutputCode"):
                cases.append({
                    "name": f"WS{wid}.T{tid}.aiOutputCode (вне подмножества: list comprehension)",
                    "code": t["aiOutputCode"],
                    "inputs": [],
                    "expect_unsupported": True,
                })

    # Эталонные решения для заданий-шаблонов (starterCode) из листов 2, 3, 4, 5, 6, 7
    reference_solutions = [
        (
            "WS2.T1.ref (максимум из 3 чисел на вложенных if-else)",
            "a = int(input())\nb = int(input())\nc = int(input())\nif a >= b:\n    if a >= c:\n        m = a\n    else:\n        m = c\nelse:\n    if b >= c:\n        m = b\n    else:\n        m = c\nprint(m)\n",
            ["12", "27", "19"],
        ),
        (
            "WS3.T3.ref (согласные буквы слова через not in)",
            'word = input()\nvowels = "АЕЁИОУЫЭЮЯ"\nres = ""\nfor ch in word.upper():\n    if ch not in vowels:\n        res = res + ch\nprint(res)\n',
            ["Код"],
        ),
        (
            "WS4.T3.ref_ok (for-else без брака)",
            'statuses = [1, 1, 1, 1, 1]\nfor s in statuses:\n    if s == 0:\n        print("Брак")\n        break\nelse:\n    print("Партия идеальна")\n',
            [],
        ),
        (
            "WS4.T3.ref_break (for-else с браком и break)",
            'statuses = [1, 1, 0, 1, 1]\nfor s in statuses:\n    if s == 0:\n        print("Брак")\n        break\nelse:\n    print("Партия идеальна")\n',
            [],
        ),
        (
            "WS5.T3.ref (второй максимум за один проход)",
            "a = [14, 28, 9, 31, 22]\nfirst = a[0]\nsecond = a[1]\nif second > first:\n    t = first\n    first = second\n    second = t\nfor i in range(2, len(a)):\n    if a[i] > first:\n        second = first\n        first = a[i]\n    elif a[i] > second:\n        second = a[i]\nprint(second)\n",
            [],
        ),
        (
            "WS6.T1.ref (агрегация оценок без sum)",
            "grades = [10, 8, 9, 3, 7, 10, 2, 8]\nexcellent = 0\ntotal = 0\nrisk = 0\nfor g in grades:\n    total += g\n    if g >= 9:\n        excellent += 1\n    if g < 4:\n        risk += 1\navg = total / len(grades)\nprint(excellent, avg, risk)\n",
            [],
        ),
        (
            "WS7.T2.ref (каноническое школьное решение списка температур)",
            "temps = [18, 21, 19, 24, 22, 17, 25]\ns = 0\nfor t in temps:\n    s += t\navg = s / len(temps)\nhot = []\nfor i in range(len(temps)):\n    if temps[i] > avg:\n        hot.append(i + 1)\nprint(avg)\nprint(hot)\n",
            [],
        ),
    ]
    for name, code, inps in reference_solutions:
        cases.append({"name": name, "code": code, "inputs": inps, "expect_unsupported": False})

    return cases


def norm_val(v: str) -> str:
    return v.replace("'", '"')


def run_cpython(code: str, inputs: list[str], max_lines: int = 300) -> dict:
    inp_iter = iter(inputs)
    out_buf = io.StringIO()
    trace_lines = []
    error_type = None
    error_msg = None

    def fake_input(prompt=""):
        if prompt:
            out_buf.write(str(prompt))
        val = next(inp_iter, "0")
        out_buf.write(str(val) + "\n")
        return str(val)

    def snap(loc):
        out = {}
        for k, v in loc.items():
            if k.startswith("__") or callable(v):
                continue
            out[k] = norm_val(repr(v))
        return out

    def tracer(frame, event, arg):
        if frame.f_code.co_filename != "<ws>":
            return tracer
        if event == "line":
            if len(trace_lines) >= max_lines:
                raise RuntimeError("STEP_LIMIT")
            trace_lines.append({"line": frame.f_lineno, "memory": snap(frame.f_locals)})
        return tracer

    glb = {"__builtins__": __builtins__, "input": fake_input}
    compiled = compile(code, "<ws>", "exec")
    with contextlib.redirect_stdout(out_buf):
        sys.settrace(tracer)
        try:
            exec(compiled, glb, glb)
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
        finally:
            sys.settrace(None)

    return {
        "error_type": error_type,
        "error_msg": error_msg,
        "stdout": out_buf.getvalue(),
        "final_vars": snap(glb),
        "line_snapshots": trace_lines,
    }


def run_js_batch(cases: list[dict]) -> list[dict]:
    driver = r"""
import { generateTrace } from './src/engine/tracer.js';
const payload = JSON.parse(await new Promise(r => { let d=''; process.stdin.on('data',c=>d+=c); process.stdin.on('end',()=>r(d)); }));
const results = [];
for (const c of payload) {
  try {
    const res = generateTrace(c.code, { inputs: c.inputs, maxSteps: 2000 });
    const errStep = res.steps.find(s => s.action === 'ERROR' || s.action === 'LIMIT_EXCEEDED');
    const last = res.steps[res.steps.length - 1];
    const lineSnapshots = res.steps
      .filter(s => s.action === 'LINE_START')
      .map(s => {
        const mem = {};
        for (const [k, v] of Object.entries(s.memory || {})) mem[k] = v.value;
        return { line: s.line, memory: mem };
      });
    const finalVars = {};
    if (last && last.memory) {
      for (const [k, v] of Object.entries(last.memory)) finalVars[k] = v.value;
    }
    results.push({
      error_action: errStep ? errStep.action : null,
      error_msg: errStep ? errStep.message : null,
      stdout: last ? last.stdout : '',
      final_vars: finalVars,
      line_snapshots: lineSnapshots,
      total_steps: res.totalSteps,
    });
  } catch (e) {
    results.push({
      error_action: 'PARSE_OR_THROW',
      error_msg: e.message,
      stdout: '',
      final_vars: {},
      line_snapshots: [],
      total_steps: 0,
    });
  }
}
process.stdout.write(JSON.stringify(results));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", driver],
        cwd=str(LAB_DIR),
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def main() -> int:
    cases = build_corpus()
    js_results = run_js_batch(cases)

    passed = 0
    failed = 0
    unsupported_clean = 0

    for c, js in zip(cases, js_results):
        if c["expect_unsupported"]:
            if js["error_action"] == "PARSE_OR_THROW" and "не поддерживаются" in (js["error_msg"] or ""):
                unsupported_clean += 1
                print(f"[UNSUPPORTED_OK] {c['name']} -> {js['error_msg']}")
            else:
                failed += 1
                print(f"[FAIL_UNSUPPORTED] {c['name']} -> {js}")
            continue

        py = run_cpython(c["code"], c["inputs"])
        py_has_err = py["error_type"] is not None
        js_has_err = js["error_action"] is not None

        err_ok = py_has_err == js_has_err
        if py_has_err and js_has_err:
            # Verify matching error category (TypeError / IndexError / STEP_LIMIT)
            if py["error_type"] == "TypeError" and "TypeError" not in (js["error_msg"] or ""):
                err_ok = False
            if py["error_type"] == "IndexError" and "Индекс" not in (js["error_msg"] or ""):
                err_ok = False
            if py["error_msg"] == "STEP_LIMIT" and js["error_action"] != "LIMIT_EXCEEDED":
                err_ok = False

        out_ok = py["stdout"] == js["stdout"]
        vars_ok = py["final_vars"] == js["final_vars"]

        # Step-by-step memory check at every statement entry for non-loop-header lines
        # (CPython fires 'line' on every loop header iteration; tracer.js fires LINE_START once per statement execution)
        step_mismatches = []
        if not py_has_err:
            py_by_line_seq = [(e["line"], e["memory"]) for e in py["line_snapshots"]]
            py_idx = 0
            for js_ev in js["line_snapshots"]:
                # advance py_idx until matching line number
                while py_idx < len(py_by_line_seq) and py_by_line_seq[py_idx][0] != js_ev["line"]:
                    py_idx += 1
                if py_idx >= len(py_by_line_seq):
                    step_mismatches.append(f"line {js_ev['line']} not found in CPython trace")
                    break
                if py_by_line_seq[py_idx][1] != js_ev["memory"]:
                    step_mismatches.append(
                        f"line {js_ev['line']} memory diff: CPython={py_by_line_seq[py_idx][1]} vs JS={js_ev['memory']}"
                    )
                py_idx += 1

        if err_ok and out_ok and vars_ok and not step_mismatches:
            passed += 1
            print(f"[PASS] {c['name']} (steps={js['total_steps']}, err={py['error_type']})")
        else:
            failed += 1
            print(f"[FAIL] {c['name']}")
            print(f"  CPython: err={py['error_type']}:{py['error_msg']} stdout={py['stdout']!r} vars={py['final_vars']}")
            print(f"  JS     : err={js['error_action']}:{js['error_msg']} stdout={js['stdout']!r} vars={js['final_vars']}")
            for m in step_mismatches[:3]:
                print(f"  STEP DIFF: {m}")

    print(f"\n=== RESULT: {passed} matched CPython 100%, {unsupported_clean} cleanly rejected (outside subset), {failed} failed (total {len(cases)} cases) ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
