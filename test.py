import asyncio
import os
import logging

import httpx

from main import RECIPE  # забираем твой пример рецепта :contentReference[oaicite:3]{index=3}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

API_URL = os.getenv("PUBLISHER_API_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "your_api_key_here")  # подставь своё значение

# Имя заголовка зависит от реализации verify_api_key.
# Если ты в security.py проверяешь, например, X-API-Key – то:
HEADERS = {
    "Content-Type": "application/json",
    "x-api-key": API_KEY,  # поправь имя заголовка под свой verify_api_key
}


async def send_publish(name: str, delay: float = 0.0):
    """
    Отправляет один запрос на /publish с твоим RECIPE
    и опрашивает /status, пока задача не завершится.
    """
    if delay:
        await asyncio.sleep(delay)

    async with httpx.AsyncClient(timeout=None) as client:
        # 1) POST /publish
        body = {
            "account_name": "VNZ.SU ВТОРОЕ ГРАЖДАНСТВО, ИММИГРАЦИЯ И ЭМИГРАЦИЯ",
            "recipe": RECIPE,
        }

        log.info("[%s] Отправляем запрос на /publish", name)
        resp = await client.post(f"{API_URL}/publish", headers=HEADERS, json=body)
        resp.raise_for_status()

        data = resp.json()
        job_id = data["job_id"]
        status = data["status"]
        log.info("[%s] Ответ /publish: job_id=%s, status=%s", name, job_id, status)

        # 2) Опрос /status/{job_id}
        while True:
            await asyncio.sleep(5)  # интервал опроса
            s_resp = await client.get(f"{API_URL}/status/{job_id}", headers=HEADERS)
            s_resp.raise_for_status()
            s_data = s_resp.json()
            s_status = s_data["status"]

            log.info("[%s] Статус job_id=%s: %s", name, job_id, s_status)

            if s_status.startswith("done") or s_status.startswith("error"):
                log.info("[%s] Задача завершена: %s", name, s_status)
                break


async def main():
    # Запускаем два запроса почти одновременно:
    # job1 – сразу, job2 – через 0.1 сек
    task1 = asyncio.create_task(send_publish("job1", delay=0.0))
    task2 = asyncio.create_task(send_publish("job2", delay=0.1))

    await asyncio.gather(task1, task2)


if __name__ == "__main__":
    asyncio.run(main())
