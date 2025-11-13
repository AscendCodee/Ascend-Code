# compiler_runner.py
import os, tempfile, subprocess, json, textwrap, shlex, sys, signal
from dataclasses import dataclass
from typing import List, Tuple, Dict

try:
    import resource  # *nix: macOS/Linux
except ImportError:
    resource = None

@dataclass
class RunResult:
    status: str  # OK/WA/TLE/RE/CE/RUNERR
    stdout: str
    stderr: str
    time_ms: int = 0
    extra: Dict = None

def _set_limits(time_sec: int, memory_mb: int):
    if resource is None:
        return  # на Windows пропустим (у тебя macOS — всё ок)
    # CPU
    resource.setrlimit(resource.RLIMIT_CPU, (time_sec, time_sec))
    # Память
    mem_bytes = memory_mb * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    except Exception:
        pass
    # Размер вывода
    resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024, 10 * 1024 * 1024))

def _run_cmd(cmd: List[str], cwd: str, input_bytes: bytes, time_sec: int, memory_mb: int) -> Tuple[str, bytes, bytes, int]:
    try:
        p = subprocess.run(
            cmd,
            cwd=cwd,
            input=input_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=time_sec + 1,
            preexec_fn=(lambda: _set_limits(time_sec, memory_mb)) if resource else None
        )
        return "OK", p.stdout, p.stderr, int(p.duration * 1000) if hasattr(p, "duration") else 0
    except subprocess.TimeoutExpired as e:
        return "TLE", e.stdout or b"", e.stderr or b"", (time_sec * 1000)
    except Exception as e:
        return "RUNERR", b"", str(e).encode(), 0

def run_one(lang: str, source: str, stdin_text: str, time_sec=2, memory_mb=256) -> RunResult:
    lang = lang.lower().strip()
    with tempfile.TemporaryDirectory(prefix="sandbox_") as td:
        if lang == "py" or lang == "python":
            src = os.path.join(td, "main.py")
            with open(src, "w", encoding="utf-8") as f:
                f.write(source)
            status, out, err, t = _run_cmd(["python3", "main.py"], td, stdin_text.encode(), time_sec, memory_mb)
            if status == "OK":
                return RunResult("OK", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})
            return RunResult(status if status != "OK" else "RE", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})

        elif lang == "cpp" or lang == "c++":
            main_cpp = os.path.join(td, "main.cpp")
            with open(main_cpp, "w", encoding="utf-8") as f:
                f.write(source)
            c_status, c_out, c_err, _ = _run_cmd(["g++", "main.cpp", "-O2", "-std=c++17", "-o", "a.out"], td, b"", 10, memory_mb)
            if c_status != "OK":
                return RunResult("CE", c_out.decode(), c_err.decode(), 0, {})
            status, out, err, t = _run_cmd(["./a.out"], td, stdin_text.encode(), time_sec, memory_mb)
            if status == "OK":
                return RunResult("OK", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})
            return RunResult(status if status != "OK" else "RE", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})

        elif lang == "java":
            # Требуем public class Main
            main_java = os.path.join(td, "Main.java")
            with open(main_java, "w", encoding="utf-8") as f:
                f.write(source)
            c_status, c_out, c_err, _ = _run_cmd(["javac", "Main.java"], td, b"", 15, memory_mb)
            if c_status != "OK":
                return RunResult("CE", c_out.decode(), c_err.decode(), 0, {})
            status, out, err, t = _run_cmd(["java", "Main"], td, stdin_text.encode(), time_sec, memory_mb)
            if status == "OK":
                return RunResult("OK", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})
            return RunResult(status if status != "OK" else "RE", out.decode(errors="ignore"), err.decode(errors="ignore"), t, {})
        else:
            return RunResult("RUNERR", "", f"Unknown language: {lang}", 0, {})

def judge_on_samples(lang: str, source: str, samples: List[Tuple[str, str]], time_sec=2, memory_mb=256) -> Dict:
    results = []
    all_ok = True
    for i, (inp, exp) in enumerate(samples, start=1):
        r = run_one(lang, source, inp, time_sec=time_sec, memory_mb=memory_mb)
        got = r.stdout.strip().replace("\r\n", "\n").strip()
        exp_norm = (exp or "").strip().replace("\r\n", "\n").strip()
        verdict = r.status
        if r.status == "OK":
            verdict = "OK" if got == exp_norm else "WA"
            if verdict != "OK":
                all_ok = False
        else:
            all_ok = False
        results.append({
            "case": i,
            "status": verdict,
            "stdout": r.stdout,
            "stderr": r.stderr,
            "time_ms": r.time_ms,
            "expected": exp
        })
    return {"overall": "OK" if all_ok else "FAILED", "results": results}