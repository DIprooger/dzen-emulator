import asyncio
import logging
from playwright.async_api import Page, expect
from captcha import solve_captcha_with_retries
from playwright.async_api import Page, expect, TimeoutError as PWTimeoutError
from asyncio import TimeoutError as AsyncTimeoutError
import re

from playwright.async_api import Page, expect
import logging
from datetime import datetime

from vkid_captcha import try_handle_vkid_iframe_captcha


log = logging.getLogger(__name__)

async def open_studio(page: Page, name_account: str ="") -> Page:
    """
    Переходит из главной Дзена в редактор-студию.
    Возвращает page, уже находящуюся на https://dzen.ru/profile/editor/create
    """
    log.info("Открываю меню профиля…")
    if name_account == "МАГАЗИН ВТОРОГО ГРАЖДАНСТВА":
        studio_url = "https://dzen.ru/profile/editor/vnz?"
        log.info(f"Переход по прямой ссылке в студию: {studio_url}")
    elif name_account == "VNZ.SU ВТОРОЕ ГРАЖДАНСТВО, ИММИГРАЦИЯ И ЭМИГРАЦИЯ":
        studio_url = "https://dzen.ru/profile/editor/vnz_su?"
        log.info(f"Переход по прямой ссылке в студию: {studio_url}")
    await page.goto(studio_url, timeout=60000, wait_until="domcontentloaded")
    log.info("Переход в студию…")

    # ── Закрытие баннера "донаты" ─────────────────────────────
    close_btn = page.locator('div[data-testid="donations-promo-banner-popup"] button[data-testid="close-button"]')
    await close_btn.wait_for(state="attached", timeout=100_000)
    if await close_btn.is_visible():
        await close_btn.click()
        log.info("Рекламный баннер 'донаты' закрыт")

    # ── Клик на плюсик (добавление новой публикации) ────────────────
    plus_btn = page.locator('button[data-testid="add-publication-button"]')
    await plus_btn.wait_for(state="visible", timeout=10_000)
    await plus_btn.click()
    log.info("Клик по кнопке '+' (добавление новой публикации)")

    # ── Клик на «Написать статью» ───────────────────────────────────
    write_btn = page.locator('label[aria-label="Написать статью"]')
    await write_btn.wait_for(state="visible", timeout=10_000)
    await write_btn.click()
    log.info("Нажата кнопка 'Написать статью'")

    # страница редактора
    await page.wait_for_selector('div[role="textbox"]', timeout=20_000)
    log.info("Страница редактора загружена")

    # Закрываем всплывающую подсказку (если она появилась)
    popup_close_btn = page.locator('div[role="button"][aria-label="Закрыть"]')
    try:
        await popup_close_btn.wait_for(state="visible", timeout=300_000)
        await popup_close_btn.click()
        log.info("Подсказка закрыта (крестик)")
    except Exception:
        log.info("Подсказка не появилась — ничего не закрываем")

    return page

async def _focus_last_block(page: Page):
    empty_block = page.locator(
        'div.zen-editor-block-paragraph:has(br[data-text="true"]):last-of-type'
    )
    await empty_block.wait_for(state='visible', timeout=15_000)
    await empty_block.click()
    return empty_block


async def _select_typed(page: Page, typed: str):
    for _ in range(len(typed)):
        await page.keyboard.press("Shift+ArrowLeft")
    # тулбар над выделением
    toolbar = page.locator('.article-editor-desktop--editor-toolbar__blockTools-d0')
    await toolbar.wait_for(state="visible", timeout=10_000)
    return toolbar


async def transposition_function(page: Page):
    await page.keyboard.press("ArrowRight")
    await page.keyboard.press("Enter")

# ──────────────────────────────── 1. Заголовок ────────────────────────────────
async def set_title(page: Page, title: str) -> None:
    """Заполняет поле заголовка (DraftJS-header)."""
    title_box = page.locator(
        'div.article-editor-desktop--editor__titleInput-2D [contenteditable="true"]'
    )
    await expect(title_box).to_be_editable(timeout=5_000)
    await title_box.fill(title)
    await asyncio.sleep(0.2)
    await title_box.press("Enter")
    await asyncio.sleep(0.5)
    log.info("❶ Заголовок установлен")


async def add_heading(page: Page, heading: str, level: int = 2, transposition: bool = True):
    assert level in (2, 3), "Только H2 или H3"
    box = await _focus_last_block(page)
    await page.keyboard.type(heading)
    toolbar = await _select_typed(page, heading)
    await toolbar.locator(f'[aria-label="Heading {level}"]').click()
    if transposition:
        await transposition_function(page)
    log.info("▸ H%d: %s", level, heading)

# ───────────────────────────── 2. Текст ──────────────────────────────
async def add_section(page: Page, text: str, transposition: bool = True) -> None:
    """
    Добавляет секцию в редакторе Дзена:
    • основной абзац
    """
    # if transposition:
    #     body_box = await _focus_last_block(page)
    await page.keyboard.type(text)
    if transposition:
        await transposition_function(page)
    await asyncio.sleep(0.3)

    log.info("❷ Добавлена секция «%s»", text[:30])


# ─────────────────── 3. Сделать ссылкой выделенный фрагмент ───────────────────
async def link_selection(page: Page, url: str, text_url: str, transposition: bool = True) -> None:
    """
    Предполагается, что нужный текст уже выделен.
    Нажимаем иконку «цепочка», вставляем URL + Enter.
    """

    for _ in range(len(text_url)):
        await page.keyboard.press("Shift+ArrowLeft")
    await asyncio.sleep(0.3)

    # 1. Клик по иконке «вставить ссылку»
    link_btn = page.locator('div.article-editor-desktop--editor-toolbar__linkTools-9h')
    await link_btn.wait_for(state="visible", timeout=3_000)
    await link_btn.click()

    # 2. Вставка адреса в появившееся поле
    link_input = page.locator(
        'div.article-editor-desktop--editor-toolbar-link-input__input-35 input'
    )
    await link_input.wait_for(state="visible", timeout=3_000)
    await link_input.fill(url)

    # 3. Подтверждаем Enter
    await page.keyboard.press("Enter")

    if transposition:
        await transposition_function(page)
    else:
        # Выйти из <a> и реактивировать ввод
        await page.keyboard.press("ArrowRight")
        await page.keyboard.press("ArrowRight")
        await asyncio.sleep(0.5)
    log.info("❸ Ссылка «%s» вставлена", url)

# ───────────────────────── 4. Картинка по ссылке / drag-n-drop ────────────────
async def insert_image_from_url(page: Page, img_url: str)-> None:
    # фокус на нужный блок
    body_box = page.locator('div[contenteditable="true"]').last
    await body_box.wait_for(state="visible", timeout=5_000)
    await body_box.focus()  # стабильнее, чем click() на реактивных редакторах
    await asyncio.sleep(0.1)

    # ——— 2. Открываем поп-ап добавления изображения
    img_btn = page.locator(
        'button.article-editor-desktop--side-button__sideButton-1z[data-tip="Вставить изображение"]'
    )
    await img_btn.wait_for(state="visible", timeout=3_000)
    await img_btn.click()

    # ——— 3. Заполняем поле «Ссылка» в появившемся окне
    img_input = page.locator(
        'div.article-editor-desktop--image-popup__urlInput-25 input[placeholder="Ссылка"]'
    )
    await img_input.wait_for(state="visible", timeout=3_000)
    await img_input.fill(img_url)

    # Никаких подтверждений не нужно: редактор сам загрузит изображение
    await asyncio.sleep(15)

    await _focus_last_block(page)

    log.info("❹ Картинка добавлена из %s", img_url)

# ─────────────────────────────── publish helper ───────────────────────────────


async def click_publish(page: Page) -> None:
    # 1) Первая кнопка
    first_btn = page.locator('button[data-testid="article-publish-btn"]')
    await expect(first_btn).to_be_enabled(timeout=10_000)
    await first_btn.click()
    log.info("Первый клик на 'Публиковать'")

    # 2) Подтверждение
    confirm_btn = page.locator('button[data-testid="publish-btn"]')
    await confirm_btn.wait_for(state="visible", timeout=10_000)
    await confirm_btn.click()
    log.info("Финальный клик на 'Опубликовать' (подтверждение)")

    # 3) Только iframe-вариант VKID
    status = await try_handle_vkid_iframe_captcha(page)

    # если капча прошлась без слайдера и оверлей исчез — добиваем подтверждение
    if status.get("appeared") and not status.get("slider") and status.get("overlay_closed"):
        try:
            if await confirm_btn.is_visible():
                await confirm_btn.click()
                log.info("Повторный клик на 'Опубликовать' после капчи")
        except Exception:
            pass
    log.info("✅ Статья опубликована")


