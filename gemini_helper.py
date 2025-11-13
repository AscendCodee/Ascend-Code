# gemini_helper.py
import os, json, requests

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")  # export GEMINI_API_KEY="AIza..."

API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

def _post_to_gemini(prompt: str) -> str:
    if not GEMINI_API_KEY:
        return "⚠️ GEMINI_API_KEY не задан. Установи переменную окружения."
    try:
        r = requests.post(
            API_URL,
            params={"key": GEMINI_API_KEY},
            headers={"Content-Type": "application/json"},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25
        )
        data = r.json()
        text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        return text or f"⚠️ Пустой ответ Gemini: {json.dumps(data)[:400]}"
    except Exception as e:
        return f"⚠️ Ошибка запроса Gemini: {e}"

def build_feedback_prompt(*, project_title: str, task_title: str, statement: str,
                          passed: bool, points: int,
                          fail_reason: str = "", hint: str = "", stderr: str = "") -> str:
    base = f"""
Ты — наставник проекта {project_title}.
Никогда не давай готовый код. Отвечай кратко (3–5 предложений), дружелюбно и мотивирующе.
Задача: {task_title}
Условие (кратко): {statement}
Баллы за задачу: {points}
"""
    if passed:
        return base + """
Результат проверки: решение верное.
Сформируй мотивирующий отзыв без кода: похвали, отметь сильную сторону и предложи микро-совет по стилю/эффективности (без конкретного кода).
"""
    else:
        return base + f"""
Результат проверки: решение неверное.
Причина/контекст (дай подсказку по сути, без кода):
{fail_reason.strip()}

StdErr (если было): {stderr.strip()[:400]}

Дай аккуратную подсказку (без кода) — на что смотреть: граничные случаи, формат ввода/вывода, алгоритм. 
Заверши одной короткой мотивирующей фразой. 
Если есть намёк от автора — учитывай:
Подсказка от автора: {hint}
"""

def make_feedback(**kwargs) -> str:
    prompt = build_feedback_prompt(**kwargs)
    text = _post_to_gemini(prompt)
    # убираем возможные блоки кода
    text = text.replace("```", "").strip()
    return text