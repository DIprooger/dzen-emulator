import asyncio, uuid, logging
from typing import List, Literal, Optional, Dict
import psutil
from utils import safe_close

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from fastapi import Depends

from dotenv import load_dotenv
from authorize import authorize_and_get_page
from publish import open_studio
from dispatcher import run_recipe
from security import verify_api_key

load_dotenv()
# ── логирование ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

# ── Pydantic-модели для валидации входящих шагов ────────────────────
class Step(BaseModel):
    type: Literal[
        "set_title", "add_heading", "add_section",
        "link_selection", "insert_image", "publish"
    ]
    # остальные поля – опциональны и совпадают по названиям с твоими kwargs
    title:        Optional[str] = None
    heading:      Optional[str] = None
    level:        Optional[int] = Field(None, ge=2, le=3)
    text:         Optional[str] = None
    url:          Optional[str] = None
    text_url:     Optional[str] = None
    img_url:      Optional[str] = None
    description:  Optional[str] = None
    transposition: Optional[bool] = True

class PublishRequest(BaseModel):
    recipe: List[Step]
    account_name: str | None = ""     # «МАГАЗИН ВТОРОГО ГРАЖДАНСТВА» и т.п.

class PublishResponse(BaseModel):
    job_id: str
    status: str

# ── in-memory «таблица» состояний ──────────────────────────────────
_JOBS: Dict[str, str] = {}          # job_id → status

# ── очередь задач: сюда кладём (job_id, body) ──────────────────────
_QUEUE: "asyncio.Queue[tuple[str, PublishRequest]]" = asyncio.Queue()

app = FastAPI(
    title="Dzen Publisher API",
    description="REST-обёртка вокруг Playwright-автопубликации",
    version="0.1.0",
)


@app.on_event("startup")
async def startup_event():
    """
    При старте приложения запускаем одного воркера,
    который по очереди выполняет задачи из _QUEUE.
    """
    log.info("🔁 Запускаем воркер очереди публикаций")
    asyncio.create_task(_worker())


@app.post("/publish", response_model=PublishResponse, status_code=202)
async def publish_endpoint(
    body: PublishRequest,
    api_key: str = Depends(verify_api_key),
):
    """
    Принимает рецепт публикации; возвращает `job_id`.
    Задачу не запускаем сразу, а кладём в очередь.
    """
    job_id = str(uuid.uuid4())
    _JOBS[job_id] = "queued"

    # Добавляем задачу в очередь
    await _QUEUE.put((job_id, body))
    log.info(f"📥 [JOB {job_id}] Поставлен в очередь. Текущий размер очереди: {_QUEUE.qsize()}")

    return PublishResponse(job_id=job_id, status=_JOBS[job_id])


@app.get("/status/{job_id}", response_model=PublishResponse)
async def status_endpoint(
    job_id: str,
    api_key: str = Depends(verify_api_key),
):
    if job_id not in _JOBS:
        raise HTTPException(404, "job_id not found")
    return PublishResponse(job_id=job_id, status=_JOBS[job_id])


COOLDOWN_SECONDS = 10  # 5 минут пауза между задачами


async def _worker():
    """
    Один бесконечный воркер, который:
    - берёт задачи из очереди;
    - помечает статус как running;
    - вызывает _run_job;
    - по завершении помечает статус done или error;
    - ЖДЁТ COOLDOWN_SECONDS перед тем, как перейти к следующей задаче.
    """
    while True:
        job_id, body = await _QUEUE.get()
        log.info(f"🚀 [JOB {job_id}] Взята из очереди. Осталось в очереди: {_QUEUE.qsize()}")
        _JOBS[job_id] = "running"

        try:
            await _run_job(job_id, body)
        except Exception as e:
            log.exception(f"❌ [JOB {job_id}] Ошибка выполнения: {e}")
            _JOBS[job_id] = f"error: {e}"
        else:
            _JOBS[job_id] = "done"
            log.info(f"✅ [JOB {job_id}] Публикация завершена успешно")
        finally:
            _QUEUE.task_done()
            log.info(f"🧺 [JOB {job_id}] Помечена как завершённая. Очередь: {_QUEUE.qsize()}")

            # Пауза перед следующей задачей
            log.info(f"⏸ [JOB {job_id}] Ожидание {COOLDOWN_SECONDS} секунд перед следующей задачей")
            await asyncio.sleep(COOLDOWN_SECONDS)



# ── сама публикация ────────────────────────────────────────────────
async def _run_job(job_id: str, body: PublishRequest):
    """
    Реальная логика публикации:
    - авторизация
    - открытие студии
    - прогон рецепта

    Статусы job здесь НЕ трогаем — этим занимается воркер.
    """
    log.info(f"🧩 [JOB {job_id}] Начало публикации")

    playwright = None
    browser = None
    page = None

    try:
        # Авторизация и открытие страницы Дзена
        page, browser, playwright = await authorize_and_get_page()
        log.info(f"🔐 [JOB {job_id}] Авторизация успешна")

        # Переход в студию
        page = await open_studio(page, name_account=body.account_name or "")
        log.info(f"📝 [JOB {job_id}] Открыт редактор")

        # Запуск рецепта
        recipe_dicts = [step.dict(exclude_none=True) for step in body.recipe]
        page = await run_recipe(page, recipe_dicts)
        log.info(f"📤 [JOB {job_id}] Рецепт выполнен")

    finally:
        await safe_close(page, browser, playwright)
        log.info(f"🧹 [JOB {job_id}] Ресурсы Playwright закрыты (если были)")
