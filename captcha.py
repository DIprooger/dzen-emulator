import asyncio
import base64
import logging
import os
from typing import Optional

import requests
from dotenv import load_dotenv
from playwright.async_api import Page, TimeoutError as PlaywrightTimeout

load_dotenv()
API_KEY = os.getenv("API_KEY_CAPTCHA")
log = logging.getLogger(__name__)


async def _upload_to_2captcha(b64_image: str) -> Optional[str]:
    """Отправляет base64-картинку в 2Captcha и возвращает ID задачи."""
    r = requests.post(
        "http://2captcha.com/in.php",
        data={"key": API_KEY, "method": "base64", "body": b64_image, "json": 1},
        timeout=30,
    )
    if r.json().get("status") == 1:
        return r.json()["request"]
    log.error("❌ 2Captcha отказала: %s", r.text)
    return None


async def _poll_2captcha(captcha_id: str, sleep_sec: int = 5, max_tries: int = 5) -> Optional[str]:
    """Опрос 2Captcha до max_tries раз; отдаёт готовое решение либо None."""
    for _ in range(max_tries):
        await asyncio.sleep(sleep_sec)
        res = requests.get(
            f"http://2captcha.com/res.php",
            params={"key": API_KEY, "action": "get", "id": captcha_id, "json": 1},
            timeout=15,
        )
        if res.json().get("status") == 1:
            return res.json()["request"]
    return None


async def solve_captcha_2captcha(page: Page) -> bool:
    """Решает капчу ОДИН раз и возвращает True/False — получилось или нет."""
    try:
        # 1. Ждём появления картинки
        img = page.locator('img.article-editor-desktop--captcha__image-qw')
        await img.wait_for(timeout=100_000)
        log.info("🧩 Найдена капча")

        # 2. Получаем base64
        image_url = await img.get_attribute("src")
        b64_image = base64.b64encode(requests.get(image_url, timeout=30).content).decode()

        # 3. Отправляем в 2Captcha
        captcha_id = await _upload_to_2captcha(b64_image)
        if not captcha_id:
            return False
        log.info("📨 2Captcha ID: %s", captcha_id)

        # 4. Ждём решения
        solution = await _poll_2captcha(captcha_id)
        if not solution:
            log.error("⏰ 2Captcha не успела прислать ответ")
            return False
        log.info("✅ Решение: %s", solution)

        # 5. Вводим решение
        input_field = page.locator("input.article-editor-desktop--input__control-xw")
        await input_field.fill(solution)

        # 6. Жмём «Опубликовать»
        pub_btn = page.locator('footer button:has-text("Опубликовать")')
        await pub_btn.wait_for(state="visible", timeout=10_000)
        await pub_btn.click()

        # 7. Проверяем, исчезла ли капча или появилось сообщение об успехе
        check_success = page.locator("text=Черновик опубликован")  # пример селектора
        try:
            await check_success.wait_for(timeout=5_000)  # успех
            return True
        except PlaywrightTimeout:
            pass

        # Если картинка капчи появилась снова или есть текст «Неверный код» — считаем ошибкой
        invalid_hint = page.locator("text=Неверный код")
        if await invalid_hint.is_visible() or await img.is_visible():
            log.warning("❌ Сайт отклонил решение")
            return False

        # Если не поняли, что произошло, считаем успехом, чтобы не зацикливаться
        return True

    except Exception:
        log.exception("Ошибка при решении капчи")
        return False


async def solve_captcha_with_retries(page: Page, max_attempts: int = 3) -> bool:
    """Зовёт solve_captcha_2captcha() до max_attempts раз, пока не пройдём капчу."""
    for attempt in range(1, max_attempts + 1):
        log.info("🔄 Попытка %d из %d", attempt, max_attempts)
        ok = await solve_captcha_2captcha(page)
        if ok:
            log.info("🚀 Капча успешно пройдена на попытке %d", attempt)
            return True

        # Капча не подошла → ждём, пока она перерисуется, или перезагружаем блок
        try:
            refresh_btn = page.locator('img.article-editor-desktop--captcha__image-1a')
            if await refresh_btn.is_visible():
                await refresh_btn.click()
                await asyncio.sleep(1)
        except PlaywrightTimeout:
            pass  # на некоторых страницах кнопки нет; можно page.reload()

    log.error("💥 Капча не пройдена за %d попыток", max_attempts)
    return False