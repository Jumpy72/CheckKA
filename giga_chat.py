import logging
import logconf  # noqa: F401
from gigachat import GigaChat
import PyPDF2
from io import BytesIO
from config import GIGACHAT_AUTH_KEY, GIGACHAT_VERIFY_SSL
import re

# Настройка логгера

logger = logging.getLogger(__name__)

# --- Глобальный системный промт ---
_system_prompt = (
    """Ты — аналитик и юрист строительной компании. Оцени PDF-отчёт подрядной организации, которая может выполнять строительные работы на многоквартирных домах.
Оцени следующие критерии:
Финансовая устойчивость (наличие положительной выручки, отсутствие признаков банкротства, нет крупных долгов или налоговой задолженности).
Судебные споры — допустим не более 1 дела за последние 12 месяцев или общая сумма по искам до 100 000 рублей.
Юридический статус — организация должна быть “Действующей”, не находиться в процессе ликвидации или банкротства.
Активность в течение последнего года — данные об операциях, отчетности, средней численности.
Среднесписочная численность сотрудников — желательно больше 1.
Риски — укажи, если присутствует: массовая смена учредителей/директоров, подозрительные адреса, короткий срок существования, фиктивная деятельность.

Выдай одну из оценок:

– Рекомендован — если всё соответствует критериям, риски отсутствуют.
– Рекомендован с ограничениями — есть отдельные замечания, но они не несут серьёзных рисков.
– Не рекомендован — если есть признаки банкротства, много судебных дел, задолженности, фиктивность или высокий риск.

Ответь строго одной фразой, в которой будет: названием организации, итоговая оценка и краткое пояснение по ключевым фактам из отчёта.
"""
)

_telegram_prompt = (
    """
    Твой ответ будет будт отправлен в telegram. Форматирование не работает, не нужно его делать. Ответ должен состоять не более 4 предложений. 
"""
)

def _normalize_text(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()

def _extract_with_pypdf2(pdf_bytes: bytes) -> str:
    reader = PyPDF2.PdfReader(BytesIO(pdf_bytes))
    pages = []
    for page in reader.pages:
        pages.append(page.extract_text() or "")
    return "\n".join(pages)

def _extract_with_pdfminer(pdf_bytes: bytes) -> str:
    try:
        from pdfminer.high_level import extract_text
        return extract_text(BytesIO(pdf_bytes)) or ""
    except Exception as e:
        logger.warning("pdfminer fallback failed: %s", e)
        return ""

def _extract_text_safely(pdf_bytes: bytes) -> str:
    text = _extract_with_pypdf2(pdf_bytes)
    if not text.strip():
        logger.info("PyPDF2 returned empty text, trying pdfminer fallback")
        text = _extract_with_pdfminer(pdf_bytes)
    return _normalize_text(text)

def get_system_prompt() -> str:
    return _system_prompt

def set_system_prompt(new_prompt: str):
    global _system_prompt
    _system_prompt = new_prompt

def analyze_pdf_with_gigachat(pdf_bytes: bytes) -> str:
    """Анализ PDF отчёта через GigaChat и выдача рекомендации"""
    full_text = _extract_text_safely(pdf_bytes)
    if not full_text:
        logger.warning("PDF does not contain extractable text")
        return "⚠️ Не удалось извлечь текст из PDF. Возможно, это скан без текста."

    logger.info("Init GigaChat client (verify_ssl=%s)", GIGACHAT_VERIFY_SSL)
    giga = GigaChat(
        credentials=GIGACHAT_AUTH_KEY,
        scope="GIGACHAT_API_PERS",
        verify_ssl_certs=GIGACHAT_VERIFY_SSL,
        model="GigaChat-2")

    logger.info("Отправка запроса в ИИ...")
    try:
        prompt = _system_prompt + "\n\n" + full_text + "\n\n" + _telegram_prompt
        res = giga.chat(prompt)
        reply = res.choices[0].message.content.strip()
        logger.info("Ответ от ИИ получен")
        return f"{reply}"
    except Exception as ex:
        logger.error(f"Ошибка ИИ: {ex}")
        return f"❌ Ошибка анализа ИИ: {ex}"

