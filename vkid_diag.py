# Оптимизированные модули VKID (без мусора и с авто‑очисткой)
from __future__ import annotations
import asyncio
import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from playwright.async_api import BrowserContext, Page, Response

__all__ = [
    "start_vkid_network_tap",
    "extract_steps_and_image",
]


async def start_vkid_network_tap(page: Page) -> Callable[[], "asyncio.Future[List[Dict[str, Any]]]"]:
    """Начать перехват ответов сети, относящихся к VK ID / VK Captcha.

    Возвращает корутину ``stop()``, которая:
      1) снимает listener,
      2) возвращает *копию* накопленных записей,
      3) очищает внутренний буфер, чтобы не было утечек памяти.
    """
    ctx: BrowserContext = page.context
    captured: List[Dict[str, Any]] = []

    async def _handle(resp: Response) -> None:
        url = resp.url
        if ("id.vk.com" in url) or ("api.vk.com" in url and "captcha" in url):
            entry: Dict[str, Any] = {
                "url": url,
                "status": resp.status,
                "headers": dict(resp.headers),
            }
            ctype = (resp.headers.get("content-type") or "").lower()
            try:
                if "application/json" in ctype:
                    entry["json"] = await resp.json()
                else:
                    text = await resp.text()
                    entry["text"] = text
                    if text.lstrip().startswith("{"):
                        try:
                            entry["json_guess"] = json.loads(text)
                        except Exception:
                            pass
            except Exception as e:  # сетевые/парсинговые сбои игнорируем
                entry["error"] = repr(e)
            captured.append(entry)

    def _listener(resp: Response) -> None:
        # Быстрая фильтрация — не создаём лишних задач на нерелевантные ответы
        u = resp.url
        if ("id.vk.com" in u) or ("api.vk.com" in u and "captcha" in u):
            asyncio.create_task(_handle(resp))

    ctx.on("response", _listener)

    async def stop() -> List[Dict[str, Any]]:
        try:
            ctx.off("response", _listener)
        except Exception:
            pass
        out = list(captured)
        captured.clear()  # очищаем буфер
        return out

    return stop


def extract_steps_and_image(captured: List[Dict[str, Any]]) -> Tuple[Optional[List[int]], Optional[str]]:
    """Извлекает ``steps`` (List[int]) и изображение капчи (base64, без data: префикса)."""
    steps: Optional[List[int]] = None
    image_b64: Optional[str] = None

    def _strip_b64(s: str) -> Optional[str]:
        s = s.strip()
        if s.startswith("data:"):
            i = s.find("base64,")
            if i != -1:
                s = s[i + 7 :]
        return s if len(s) >= 32 else None

    def _walk(obj: Any) -> None:
        nonlocal steps, image_b64
        if isinstance(obj, dict):
            for k, v in obj.items():
                lk = k.lower()
                if steps is None and lk in ("steps", "solution") and isinstance(v, list) and all(isinstance(x, int) for x in v):
                    steps = v
                elif image_b64 is None and lk in ("image", "preview") and isinstance(v, str):
                    b64 = _strip_b64(v)
                    if b64:
                        image_b64 = b64
                if (steps is None or image_b64 is None) and isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(obj, list):
            for it in obj:
                if steps and image_b64:
                    break
                _walk(it)

    for it in captured:
        js = it.get("json")
        if js is None:
            txt = it.get("text")
            if isinstance(txt, str) and txt.lstrip().startswith("{"):
                try:
                    js = json.loads(txt)
                except Exception:
                    js = it.get("json_guess")
        if isinstance(js, dict):
            _walk(js)
            if steps and image_b64:
                break

    return steps, image_b64
