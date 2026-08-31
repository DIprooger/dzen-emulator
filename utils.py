import psutil
import logging


log = logging.getLogger(__name__)

async def safe_close(page=None, browser=None, playwright=None):
    try:
        if page and not page.is_closed():
            await page.close()
            log.info("🔻 Страница закрыта")
    except Exception as e:
        log.warning("⚠ Ошибка при закрытии page: %s", e)

    try:
        if browser:
            await browser.close()
            log.info("🔻 Браузер закрыт")
    except Exception as e:
        log.warning("⚠ Ошибка при закрытии browser: %s", e)

    try:
        if playwright:
            await playwright.stop()
            log.info("🔻 Playwright остановлен")
    except Exception as e:
        log.warning("⚠ Ошибка при остановке Playwright: %s", e)
