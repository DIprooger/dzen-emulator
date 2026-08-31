import json, logging, inspect
from playwright.async_api import Page
from typing import Any, List
from publish import (  # функции из прошлого ответа
    set_title, add_section, link_selection,
    insert_image_from_url, add_heading, click_publish
)

log = logging.getLogger(__name__)

# соответствие "type" → функция
_ACTION_MAP: dict[str, callable] = {
    "set_title":      set_title,
    "add_heading": add_heading,
    "add_section":    add_section,
    "link_selection": link_selection,
    "insert_image":   insert_image_from_url,
    "publish":        click_publish,
}

async def handle_action(page: Page, action: dict) -> None:
    """Вызывает нужную функцию-обработчик по ключу `type`."""
    a_type: str = action.get("type", "")
    if a_type not in _ACTION_MAP:
        raise ValueError(f"Неизвестный тип действия: {a_type}")

    func = _ACTION_MAP[a_type]
    sig = inspect.signature(func)
    kwargs = {k: v for k, v in action.items() if k in sig.parameters}

    try:
        await func(page, **kwargs)
        log.info("✔ Выполнено действие %s", a_type)
    except Exception as e:
        log.exception("❌ Ошибка при выполнении действия %s: %s", a_type, e)
        raise

async def run_recipe(page: Page, recipe_data: Any) -> Page:
    """
    Принимает либо list шагов, либо JSON-строку/байты с этим списком.
    """

    if isinstance(recipe_data, (str, bytes, bytearray)):
        recipe: List[dict] = json.loads(recipe_data)
    else:
        recipe = recipe_data

    if not isinstance(recipe, list):
        raise ValueError("JSON верхнего уровня должен быть списком")

    for step in recipe:
        await handle_action(page, step)
    return page
