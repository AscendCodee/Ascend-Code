# compiler_runner.py
import subprocess, tempfile, shutil
from pathlib import Path

def run_user_code(lang: str, code: str, input_data: str, time_limit_sec: int = 2):
    """
    Выполняет один тест.
    Возвращает: (ok:bool, stdout:str, stderr:str)
    ⚠️ Для продакшена изолируй в Docker/Firejail. Здесь — минимально рабочее.
    """
    tmpdir = Path(tempfile.mkdtemp(prefix="ascend_run_"))
    try:
        if lang == "python":
            src = tmpdir / "main.py"
            src.write_text(code, encoding="utf-8")
            cmd = ["python3", str(src)]

        elif lang == "cpp":
            src = tmpdir / "main.cpp"
            exe = tmpdir / "main.out"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                ["g++", "-std=c++17", "-O2", "-pipe", str(src), "-o", str(exe)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            if comp.returncode != 0:
                return False, "", f"Ошибка компиляции C++:\n{comp.stderr[:1500]}"
            cmd = [str(exe)]

        elif lang == "java":
            src = tmpdir / "Main.java"
            src.write_text(code, encoding="utf-8")
            comp = subprocess.run(
                ["javac", str(src)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            if comp.returncode != 0:
                return False, "", f"Ошибка компиляции Java:\n{comp.stderr[:1500]}"
            cmd = ["java", "-Xmx128m", "-Dfile.encoding=UTF-8", "Main"]

        else:
            return False, "", "Неизвестный язык."

        run = subprocess.run(
            cmd,
            input=input_data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=time_limit_sec,
            cwd=str(tmpdir)
        )
        return True, run.stdout, run.stderr

    except subprocess.TimeoutExpired:
        return False, "", "Превышено время выполнения."
    except Exception as e:
        return False, "", f"Ошибка запуска: {e}"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)