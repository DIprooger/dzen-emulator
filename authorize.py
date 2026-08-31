import asyncio
import os
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page, Browser, Error as PWError
from undetected_playwright import Tarnished

# ── логирование ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

# ── конфиг ───────────────────────────────────────────────────────────
load_dotenv()
EMAIL = os.getenv("DZEN_EMAIL")
PASS = os.getenv("DZEN_PASS")
PHONE = os.getenv("DZEN_PHONE")
STORAGE_FILE = Path("dzen_state.json")

# сколько хранить state (по-умолчанию сутки)
STATE_TTL = timedelta(days=1)

if not (EMAIL and PASS):
    log.critical("DZEN_EMAIL / DZEN_PASS отсутствуют в окружении")
    raise RuntimeError("DZEN_EMAIL / DZEN_PASS отсутствуют в окружении")


# ── вспомогалка ──────────────────────────────────────────────────────
def state_is_fresh(path: Path, ttl: timedelta = STATE_TTL) -> bool:
    """True, если файл существует и ему меньше, чем ttl."""
    if not path.exists():
        return False
    # mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    # fresh = datetime.now(tz=timezone.utc) - mtime < ttl
    log.debug("Файл state %s — существует: %s")
    return True


# ── основная функция ────────────────────────────────────────────────
async def authorize_and_get_page() -> tuple[Page, Browser, str]:
    """
    Авторизуется на vc.ru (или восстанавливает state) и
    возвращает (page, browser). При исключении логирует
    ошибку и закрывает браузер.
    """
    playwright = await async_playwright().start()
    browser: Browser | None = None

    try:
        browser = await playwright.chromium.launch(
                channel = "chrome",
                headless = True,
                args =
                ["--start-maximized",
                "--window-size=1920,1080",
                "--disable-blink-features=AutomationControlled"],
           )
        log.info("Chromium запущен")

        # ── вариант 1: state ещё свежий ────────────────────────────
        if state_is_fresh(STORAGE_FILE):
            context = await browser.new_context(
                no_viewport=True,
                locale="ru-RU",
                timezone_id="Europe/Moscow",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                storage_state=str(STORAGE_FILE),
            )
            log.info("Сессия восстановлена из %s", STORAGE_FILE)
            page = await context.new_page()
            await page.goto("https://dzen.ru/", timeout=60000, wait_until="domcontentloaded")
            log.info("После восстановления открыт https://dzen.ru/")
            return page, browser, playwright

        # ── если state устарел, подчистим ───────────────────────────
        if STORAGE_FILE.exists():
            STORAGE_FILE.unlink(missing_ok=True)
            log.info("Старая сессия старше %s — файл удалён", STATE_TTL)

        # ── вариант 2: логинимся заново ────────────────────────────
        log.info("Сессия не найдена или устарела — выполняем авторизацию")
        context = await browser.new_context(
            no_viewport=True,
            locale="ru-RU",
            timezone_id="Europe/Moscow",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        Tarnished.apply_stealth(context)
        log.debug("Stealth применён")

        page = await context.new_page()
        await page.goto("https://dzen.ru/", wait_until="domcontentloaded", timeout=60_000)
        log.debug("Открыта главная dzen.ru")

        await page.click('text=Войти', timeout=15_000)

        #--------------------------------------------------------------------------------------------------------------
        # Ждём кнопку "Войти через Яндекс ID"
        ya_button = page.locator('a:has-text("Войти через Яндекс ID")')
        await ya_button.wait_for(state="visible", timeout=15_000)
        log.info("Кнопка 'Войти через Яндекс ID' найдена")

        # Кликаем по кнопке
        await ya_button.click()
        log.info("Нажата кнопка 'Войти через Яндекс ID'")

        # Ждём загрузки формы Яндекса
        await page.wait_for_url("https://passport.yandex.ru/auth*", timeout=15_000)
        log.info("Переход на страницу авторизации Яндекса")

        # Ждём появления поля ввода логина
        await page.wait_for_selector('input[name="login"]', timeout=10_000)
        log.info("Поле ввода логина найдено")

        # Вводим логин
        await page.fill('input[name="login"]', EMAIL)
        log.info("Логин введён: %s", EMAIL)

        # Ждём кнопку "Войти через Яндекс ID"
        await page.wait_for_selector('button#passp\\:sign-in', timeout=10_000)
        await page.click('button#passp\\:sign-in')
        log.info("Нажата кнопка 'Войти'")

        # Ждём поле для ввода пароля
        await page.wait_for_selector('input#passp-field-passwd', timeout=10_000)
        log.info("Поле для пароля найдено")

        # Вводим пароль
        await page.fill('input#passp-field-passwd', PASS)
        log.info("Пароль введён")

        # Ждём и нажимаем кнопку "Продолжить"
        await page.wait_for_selector('button#passp\\:sign-in', timeout=10_000)
        await page.click('button#passp\\:sign-in')
        log.info("Нажата кнопка 'Продолжить'")

        # ── 2-FA: код из письма (или SMS) ───────────────────────────────────
        try:
            # Ждём появления любого поля с кодом (письмо или SMS)
            await page.wait_for_selector(
                'input#passp-field-confirmation-code, input#passp-field-phoneCode',
                timeout=10_000
            )
        except PWError:
            log.warning("Поле для ввода кода не появилось – возможно push-подтверждение")
        else:
            # Определяем, какое именно поле видимо
            if await page.locator('input#passp-field-confirmation-code').is_visible():
                code_selector = 'input#passp-field-confirmation-code'
                code_source = "письма"
            else:
                code_selector = 'input#passp-field-phoneCode'
                code_source = "SMS"

            # Просим пользователя ввести код в консоли
            code = input(f"⏳ Введите код из {code_source}: ").strip()
            await page.fill(code_selector, code)
            log.info("Код из %s введён", code_source)

            # Нажимаем «Продолжить»
            await page.click('button[data-t="button:action"]')
            log.info("Кнопка 'Продолжить' нажата после ввода кода")

        # Ожидаем редирект на Dzen
        await page.wait_for_url("https://dzen.ru/*", timeout=20_000)
        log.info("Успешный вход на dzen.ru")

        # Сохраняем session state
        await context.storage_state(path=str(STORAGE_FILE))
        log.info("Состояние авторизации сохранено")

        return page, browser, playwright

    except PWError as exc:
        log.exception("Playwright-ошибка во время авторизации: %s", exc)
        raise
    except Exception as exc:
        log.exception("Непредвиденная ошибка авторизации: %s", exc)
        raise
