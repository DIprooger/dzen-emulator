from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import aiohttp
from playwright.async_api import Page, TimeoutError

from vkid_diag import extract_steps_and_image, start_vkid_network_tap

log = logging.getLogger(__name__)

# ───────────────────────────── артефакты/очистка ─────────────────────────────
ArtifactsMode: type = Literal["never", "on_error", "always"]  # type alias for readability


def _should_write(mode: ArtifactsMode, *, on_error: bool) -> bool:
    if mode == "always":
        return True
    if mode == "on_error":
        return on_error
    return False


def _rm_silent(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except Exception:
        log.debug("Can't remove %s", path)


# ───────────────────────────── helpers ─────────────────────────────
async def dump_page_state_json(
    page: Page,
    outfile: str,
    *,
    frame_selector: str = 'iframe[src*="id.vk.com/not_robot_captcha"]',
) -> str:
    """Сохранить минимум диагностической информации (по вызову)."""
    path = Path(outfile)
    path.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "page_url": page.url,
    }
    try:
        data["page_html"] = await page.content()
    except Exception as e:
        data["page_html_error"] = repr(e)
    try:
        frame = page.frame_locator(frame_selector)
        data["iframe_outer_html"] = await frame.locator(":root").evaluate(
            "n => n.ownerDocument.documentElement.outerHTML"
        )
    except Exception as e:
        data["iframe_collect_error"] = repr(e)

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("💾 JSON: %s", path)
    return str(path)

def _to_int(v: Any, default: int) -> int:
    try:
        return int(v) if v is not None else default
    except Exception:
        return default


# ───────── 2Captcha: VKCaptchaImageTask (API v2) ─────────
async def solve_vkid_via_2captcha_image(
    api_key: str,
    *,
    image_b64: str,
    steps: List[int],
    poll_interval_s: float = 2.0,
    overall_timeout_s: int = 120,
    artifacts_dir: str = "artifacts",
    artifacts_mode: ArtifactsMode = "never",
) -> Dict[str, Any]:
    """Создаёт VKCaptchaImageTask и ждёт результат. Без мусора на диске.

    Возвращает dict со стадией и данными ответа. JSON‑файл результата пишется
    только при ``artifacts_mode == 'always'``.
    """
    create_url = "https://api.2captcha.com/createTask"
    result_url = "https://api.2captcha.com/getTaskResult"

    async with aiohttp.ClientSession() as sess:
        async with sess.post(
            create_url,
            json={
                "clientKey": api_key,
                "task": {"type": "VKCaptchaImageTask", "image": image_b64, "steps": steps},
            },
        ) as r:
            cr = await r.json(content_type=None)

        if cr.get("errorId"):
            log.error("2Captcha createTask error: %s", cr)
            return {"stage": "createTask", "response": cr}

        task_id = cr.get("taskId")
        log.info("2Captcha task created: %s", task_id)

        t0 = time.monotonic()
        last: Dict[str, Any] = {}
        while True:
            if time.monotonic() - t0 > overall_timeout_s:
                log.error("2Captcha getTaskResult timeout (taskId=%s)", task_id)
                return {"stage": "getTaskResult", "timeout": True, "last": last, "taskId": task_id}

            async with sess.post(result_url, json={"clientKey": api_key, "taskId": task_id}) as r:
                rr = await r.json(content_type=None)
            last = rr

            if rr.get("errorId"):
                log.error("2Captcha getTaskResult error: %s", rr)
                return {"stage": "getTaskResult", "response": rr, "taskId": task_id}

            if rr.get("status") == "ready":
                sol = rr.get("solution") or {}
                log.info(
                    "2Captcha ready: best_step=%s, answer_len=%s",
                    sol.get("best_step"),
                    len((sol.get("answer") or "")),
                )
                if _should_write(artifacts_mode, on_error=False):
                    out = Path(artifacts_dir) / f"vkid_2captcha_result_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(json.dumps(rr, ensure_ascii=False, indent=2), encoding="utf-8")
                    log.info("💾 2Captcha result JSON: %s", out)
                return {"stage": "done", "response": rr, "taskId": task_id}

            await asyncio.sleep(poll_interval_s)


# ───────── протяжка слайдера ─────────
async def _drag_slider_to_target_value(
    page: Page,
    target_value: int,
    *,
    frame_selector: str = 'iframe[src*="id.vk.com/not_robot_captcha"]',
    settle_step_ms: int = 350,
    step_sleep_ms: int = 25,
) -> int:
    """Тянет ползунок до target_value, имитируя человека. Возвращает достигнутый value."""
    frame = page.frame_locator(frame_selector)
    host = frame.locator('.vkc__SwipeButton-module__host')
    thumb = frame.locator('[data-type="thumb"].vkc__SwipeButton-module__thumb')
    rng = frame.locator('input.vkc__SliderThumb-module__nativeInput[type="range"]')

    await host.wait_for(state="visible")
    await thumb.wait_for(state="visible")
    await rng.wait_for(state="visible")

    host_box = await host.bounding_box()
    thumb_box = await thumb.bounding_box()
    if not host_box or not thumb_box:
        raise RuntimeError("Slider bounding box missing")

    min_v = _to_int(await rng.get_attribute("min"), 0)
    max_v = _to_int(await rng.get_attribute("max"), 49)
    cur_v = _to_int(
        await rng.get_attribute("value"), _to_int(await host.get_attribute("data-value"), 0)
    )

    step_px = host_box["width"] / max(1, (max_v - min_v))
    y = thumb_box["y"] + thumb_box["height"] / 2
    x = thumb_box["x"] + thumb_box["width"] / 2

    await page.mouse.move(x, y)
    await page.mouse.down()

    overlay = page.locator('div[data-test-id="captcha-widget"]')
    while cur_v < target_value:
        x += step_px
        await page.mouse.move(x, y, steps=2)

        t0 = time.monotonic()
        while (time.monotonic() - t0) * 1000 < settle_step_ms:
            nv = _to_int(await rng.get_attribute("value"), -1)
            hv = _to_int(await host.get_attribute("data-value"), -1)
            if nv >= target_value or hv >= target_value:
                cur_v = max(nv, hv)
                break
            await asyncio.sleep(step_sleep_ms / 1000)

        if await overlay.count() == 0 or not await overlay.is_visible():
            break

        cur_v = max(
            _to_int(await rng.get_attribute("value"), cur_v),
            _to_int(await host.get_attribute("data-value"), cur_v),
        )

    try:
        await page.mouse.up()
    except Exception:
        pass

    return cur_v


# ───────── основной обработчик ─────────
async def try_handle_vkid_iframe_captcha(
    page: Page,
    *,
    artifacts_dir: str = "artifacts",
    artifacts_mode: ArtifactsMode = "never",
    cleanup_artifacts_on_success: bool = True,
    overlay_timeout_ms: int = 80_000,
    checkbox_timeout_ms: int = 50_000,
    slider_detect_timeout_ms: int = 40_000,
    two_captcha_api_key: Optional[str] = None,
    max_attempts: int = 3,
    network_settle_ms: int = 400,
) -> Dict[str, Any]:
    """Пытается решить VKID капчу в iframe с помощью 2Captcha и слайдера.
    Не мусорит: перехват сети снимается всегда; артефакты по on_error/always; при успехе чистит временные файлы.
    """
    # фиксируем логгер и стартовый таймер
    log = logging.getLogger("vkid_captcha")
    t0 = time.monotonic()
    log.info(
        "▶️ VKID старт: overlay_timeout=%dms, checkbox_timeout=%dms, slider_timeout=%dms, max_attempts=%d",
        overlay_timeout_ms, checkbox_timeout_ms, slider_detect_timeout_ms, max_attempts
    )

    tmp_files: List[Path] = []

    def _record(path_str: Optional[str]) -> None:
        if path_str:
            tmp_files.append(Path(path_str))

    res: Dict[str, Any] = {
        "appeared": False,
        "slider": False,
        "overlay_closed": False,
        "snapshot_start": None,
        "screenshot_start": None,
        "two_captcha_taskId": None,
        "two_captcha_stage": None,
        "accepted": False,
        "rejected": False,
        "snapshot_final": None,
        "screenshot_final": None,
        "attempts": [],
        "attempts_made": 0,
        "max_attempts": max_attempts,
    }

    overlay = page.locator('div[data-test-id="captcha-widget"]')
    try:
        await overlay.wait_for(state="visible", timeout=overlay_timeout_ms)
    except TimeoutError:
        log.info(
            "⏭️ VKID: overlay не появился за %d мс — выходим (dt=%.1fs, url=%s)",
            overlay_timeout_ms, time.monotonic() - t0, page.url
        )
        return res  # капча не появилась

    res["appeared"] = True
    log.info("🟡 VKID: overlay виден — начинаю попытки (max=%d)", max_attempts)

    frame = page.frame_locator('iframe[src*="id.vk.com/not_robot_captcha"]')
    checkbox_clicked = False

    for attempt in range(1, max_attempts + 1):
        t_attempt = time.monotonic()
        log.info("— ▶️ Попытка %d/%d (checkbox_clicked=%s)", attempt, max_attempts, checkbox_clicked)

        attempt_info: Dict[str, Any] = {
            "attempt": attempt,
            "refreshed": False,
            "accepted": False,
            "rejected": False,
        }
        res["attempts_made"] = attempt

        # Уже закрыто?
        try:
            if not await overlay.is_visible():
                res.update({"overlay_closed": True, "accepted": True})
                log.info("✅ VKID: overlay уже закрыт до начала попытки %d (dt=%.1fs)", attempt, time.monotonic() - t_attempt)
                if _should_write(artifacts_mode, on_error=False):
                    ts2 = datetime.now().strftime("%Y%m%d_%H%M%S")
                    res["snapshot_final"] = await dump_page_state_json(page, f"{artifacts_dir}/vkid_slider_final_{ts2}.json")
                    _record(res["snapshot_final"]); _record(res["screenshot_final"])
                    log.info("💾 Диагностика сохранена: %s", res["snapshot_final"])
                res["attempts"].append(attempt_info)
                break
        except Exception as e:
            log.debug("Не удалось проверить видимость overlay перед попыткой %d: %r", attempt, e)

        # 1) Перехват сети для этой попытки
        stop_tap = await start_vkid_network_tap(page)
        log.debug("Попытка %d: перехват сети VKID включён", attempt)

        # 2) Триггер нового getContent
        if not checkbox_clicked:
            label = frame.locator('label:has(#not-robot-captcha-checkbox)')
            checkbox = frame.locator('#not-robot-captcha-checkbox')
            try:
                log.debug("Попытка %d: клик по чекбоксу — жду captchaNotRobot.getContent", attempt)
                try:
                    async with page.expect_response(lambda r: "captchaNotRobot.getContent" in r.url, timeout=30_000):
                        await label.click(timeout=checkbox_timeout_ms)
                except TimeoutError:
                    await checkbox.check(force=True, timeout=checkbox_timeout_ms)
                checkbox_clicked = True
                log.info("Попытка %d: чекбокс активирован", attempt)
            except Exception as e:
                log.warning("Попытка %d: не удалось активировать чекбокс: %r", attempt, e)
                try:
                    await page.wait_for_timeout(network_settle_ms)
                except Exception:
                    pass
                captured = await stop_tap()
                log.debug("Попытка %d: перехват сети выключен (captured=%d)", attempt, len(captured))
                res["attempts"].append(attempt_info)
                break
        else:
            refreshed = await _refresh_and_wait_getcontent(page, frame, timeout_ms=30_000)
            attempt_info["refreshed"] = bool(refreshed)
            log.info("Попытка %d: refresh=%s", attempt, refreshed)

        # 3) Ждём появления слайдера
        has_slider = await _wait_slider(frame, slider_detect_timeout_ms)
        log.info("Попытка %d: slider_detected=%s", attempt, has_slider)
        if not has_slider:
            # Возможно, оверлей закрылся сам
            try:
                await overlay.wait_for(state="detached", timeout=6_000)
                res.update({"overlay_closed": True, "accepted": True})
                attempt_info["accepted"] = True
                log.info("✅ Попытка %d: overlay исчез без слайдера (dt=%.1fs)", attempt, time.monotonic() - t_attempt)
            except TimeoutError:
                try:
                    await page.wait_for_timeout(network_settle_ms)
                except Exception:
                    pass
                captured = await stop_tap()  # снимаем listener
                log.debug("Попытка %d: перехват сети выключен (captured=%d)", attempt, len(captured))
            res["attempts"].append(attempt_info)
            break

        res["slider"] = True

        # 4) Останавливаем tap и достаём steps/image
        try:
            await page.wait_for_timeout(network_settle_ms)
        except Exception:
            pass
        captured = await stop_tap()
        log.debug("Попытка %d: перехват сети выключен (captured=%d)", attempt, len(captured))

        steps, image_b64 = extract_steps_and_image(captured)
        log.info(
            "Попытка %d: извлечено steps=%s, image=%s",
            attempt,
            f"{len(steps)}" if steps else "нет",
            "есть" if image_b64 else "нет",
        )
        if not steps or not image_b64:
            log.warning("Попытка %d: нет steps/image — %s", attempt, "повтор" if attempt < max_attempts else "выход")
            res["attempts"].append(attempt_info)
            if attempt < max_attempts:
                continue
            else:
                if _should_write(artifacts_mode, on_error=True):
                    ts2 = datetime.now().strftime("%Y%m%d_%H%M%S")
                    res["snapshot_final"] = await dump_page_state_json(page, f"{artifacts_dir}/vkid_slider_final_{ts2}.json")
                    _record(res["snapshot_final"]); _record(res["screenshot_final"])
                    log.info("💾 Диагностика сохранена (нет steps/image): %s", res["snapshot_final"])
                break

        # 5) 2Captcha
        api_key = (
            two_captcha_api_key
            or os.getenv("TWO_CAPTCHA_API_KEY")
            or os.getenv("2CAPTCHA_API_KEY")
            or os.getenv("TWOCAPTCHA_API_KEY")
        )
        if not api_key:
            log.warning("Попытка %d: 2Captcha API key не задан — прерываю", attempt)
            res["attempts"].append(attempt_info)
            break

        log.info("Попытка %d: отправляю задачу в 2Captcha (steps=%d, img=%s)", attempt, len(steps), "ok")
        resp2c = await solve_vkid_via_2captcha_image(
            api_key,
            image_b64=image_b64,
            steps=steps,
            artifacts_dir=artifacts_dir,
            artifacts_mode=artifacts_mode,
        )
        res["two_captcha_stage"] = resp2c.get("stage")
        res["two_captcha_taskId"] = resp2c.get("taskId")
        attempt_info["two_captcha_stage"] = resp2c.get("stage")
        attempt_info["two_captcha_taskId"] = resp2c.get("taskId")
        log.info("Попытка %d: 2Captcha stage=%s task=%s", attempt, resp2c.get("stage"), resp2c.get("taskId"))

        if resp2c.get("stage") != "done":
            log.warning("Попытка %d: 2Captcha не дала решение (stage=%s) — %s",
                        attempt, resp2c.get("stage"), "повтор" if attempt < max_attempts else "выход")
            res["attempts"].append(attempt_info)
            if attempt < max_attempts:
                continue
            else:
                break

        sol = (resp2c.get("response") or {}).get("solution") or {}
        best_step = int(sol.get("best_step", 0))
        attempt_info["best_step"] = best_step
        log.info("Попытка %d: target_step=%d — начинаю протяжку слайдера", attempt, best_step)

        try:
            reached = await _drag_slider_to_target_value(page, best_step)
            log.info("Попытка %d: slider reached=%s (target=%s)", attempt, reached, best_step)
        except Exception as e:
            log.exception("Попытка %d: ошибка при протяжке слайдера: %r", attempt, e)

        # 6) Проверяем исход
        try:
            await overlay.wait_for(state="detached", timeout=60_000)
            res.update({"accepted": True, "overlay_closed": True})
            attempt_info["accepted"] = True
            log.info("✅ Попытка %d: принято — overlay исчез (dt=%.1fs)", attempt, time.monotonic() - t_attempt)
            if _should_write(artifacts_mode, on_error=False):
                ts2 = datetime.now().strftime("%Y%m%d_%H%M%S")
                res["snapshot_final"] = await dump_page_state_json(page, f"{artifacts_dir}/vkid_slider_final_{ts2}.json")
                _record(res["snapshot_final"]); _record(res["screenshot_final"])
                log.info("💾 Диагностика сохранена (success): %s", res["snapshot_final"])
            res["attempts"].append(attempt_info)
            break
        except TimeoutError:
            err_any = frame.locator(":text-is('Неверно'), :text-is('Попробуйте ещё раз')")
            refresh_btn = frame.locator("button:has-text('Обновите картинку')")
            still_overlay = await overlay.is_visible()
            if await err_any.first.is_visible() or await refresh_btn.first.is_visible() or still_overlay:
                res["rejected"] = True
                attempt_info["rejected"] = True
                log.info("❌ Попытка %d: отклонено — overlay остаётся (dt=%.1fs)", attempt, time.monotonic() - t_attempt)
                res["attempts"].append(attempt_info)
                if attempt < max_attempts:
                    continue
                else:
                    if _should_write(artifacts_mode, on_error=True):
                        ts2 = datetime.now().strftime("%Y%m%d_%H%M%S")
                        res["snapshot_final"] = await dump_page_state_json(page, f"{artifacts_dir}/vkid_slider_final_{ts2}.json")
                        _record(res["snapshot_final"]); _record(res["screenshot_final"])
                        log.info("💾 Диагностика сохранена (reject): %s", res["snapshot_final"])
                    break
            else:
                log.info("ℹ️ Попытка %d: overlay не исчез, но ошибок не видно — выходим из цикла", attempt)
                res["attempts"].append(attempt_info)
                break

    # Финальная очистка артефактов при успехе
    if res.get("accepted") and cleanup_artifacts_on_success:
        for p in tmp_files:
            _rm_silent(p)
        res["snapshot_final"] = None
        res["screenshot_final"] = None
        log.debug("🧹 Временные файлы капчи удалены (успех)")

    log.info(
        "⏹ VKID завершён: appeared=%s, slider=%s, accepted=%s, rejected=%s, attempts=%d/%d, dt=%.1fs",
        res["appeared"], res["slider"], res["accepted"], res["rejected"],
        res["attempts_made"], res["max_attempts"], time.monotonic() - t0
    )
    return res



# ───────── вспомогательные детекторы ─────────
async def _captcha_state(frame, overlay) -> Literal["closed", "refresh", "error", "ready"]:
    try:
        if not await overlay.is_visible():
            return "closed"
    except Exception:
        return "closed"

    refresh_btn = frame.locator("button:has-text('Обновите картинку')")
    if await refresh_btn.first.is_visible():
        return "refresh"

    err_text = frame.locator(":text-is('Неверно'), :text-is('Попробуйте ещё раз')")
    if await err_text.first.is_visible():
        return "error"

    return "ready"


async def _wait_slider(frame, timeout_ms: int) -> bool:
    slider_union = frame.locator(
        ":is(.vkc__SwipeButton-module__host, .vkc__SliderCaptcha-module__content, input.vkc__SliderThumb-module__nativeInput[type='range'])"
    )
    try:
        await slider_union.first.wait_for(state="visible", timeout=timeout_ms)
        return True
    except TimeoutError:
        return False


async def _refresh_and_wait_getcontent(page: Page, frame, timeout_ms: int = 8000) -> bool:
    """Кликаем refresh и ждём новый captchaNotRobot.getContent."""
    refresh = frame.locator(
        "button:has-text('Обновите картинку'), button[aria-label*='Обновить изображение'], button:has-text('Обновить')"
    ).first

    if not await refresh.is_visible():
        return False

    # ждём, когда кнопка станет активной
    for _ in range(20):
        dis = await refresh.get_attribute("disabled")
        aria = await refresh.get_attribute("aria-disabled")
        if not dis and (aria is None or aria == "false"):
            break
        await page.wait_for_timeout(300)

    try:
        async with page.expect_response(lambda r: "captchaNotRobot.getContent" in r.url, timeout=timeout_ms):
            await refresh.click()
        return True
    except Exception:
        try:
            await refresh.click()
        except Exception:
            return False
        return True
