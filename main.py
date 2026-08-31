import asyncio
import os

import logging

from authorize import authorize_and_get_page
from dispatcher import run_recipe
from publish import open_studio

# ── логирование ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


RECIPE = [
    # ───────── заголовок статьи
    {"type": "set_title", "title": "Энергосбережение в современных жилых домах Любляны"},
    {"type": "add_heading", "heading": "Введение в проблемы энергосбережения: Контекст Любляны", "level": 3},
    {"type": "add_section", "text": """В последние годы проблема энергосбережения становится все более актуальной для многих городов, и Любляна не является исключением. С учетом растущих цен на энергоносители и необходимости сокращения углеродных выбросов, местные власти и жители начинают осознавать важность эффективного использования ресурсов. В этом контексте Любляна, как столица Словении, активно внедряет стратегии по улучшению энергоэффективности в жилом секторе.

Городская инфраструктура, включая жилые дома, требует комплексного подхода к модернизации. Это не только улучшение теплоизоляции и установка энергоэффективных окон, но и использование возобновляемых источников энергии. Важным аспектом является также образование и информирование граждан о возможностях энергосбережения, что позволяет сформировать более устойчивое общество, готовое к изменениям.

В условиях глобальных изменений климата и повышения социальной ответственности, Любляна стремится стать примером для других городов, показывая, как можно эффективно сочетать комфорт и эффективность. Понимание местного контекста и специфики зданий является ключом к успешной реализации программ, направленных на энергосбережение и устойчивое развитие."""},
    # ───────── шапка и ссылка на сайт
    {"type": "insert_image",
     "img_url": "https://drive.google.com/uc?export=download&id=12AvKLyVDkSCyWqGjPXPRUo6ityT8_P5f", "description": "Энергосбережение в современных жилых домах Любляны"},
    {"type": "add_heading", "heading": "Инновационные решения для энергоэффективности: Практические примеры", "level": 3},
    {"type": "add_section", "text": """В последние годы в Любляне наблюдается активное внедрение инновационных решений для повышения энергоэффективности жилых домов. Одним из ярких примеров является использование солнечных панелей, которые не только обеспечивают жильцов экологически чистой энергией, но и существенно снижают счета за электричество. В некоторых новых жилых комплексах интегрированы системы хранения энергии, позволяющие аккумулировать излишки солнечной энергии для использования в вечерние часы.

Еще одним интересным решением стало применение умных терморегуляторов, которые адаптируют температуру в помещениях в зависимости от времени суток и присутствия жильцов. Такие устройства не только повышают комфорт, но и позволяют экономить на отоплении. Вдобавок, многие дома в Любляне оснащены высокоэффективными теплоизоляционными материалами, которые значительно уменьшают теплопотери.

Также стоит отметить использование систем рекуперации воздуха, которые обеспечивают постоянный приток свежего воздуха без потерь тепла. Эти технологии не только способствуют созданию здорового микроклимата, но и помогают снизить потребление энергии для обогрева. В совокупности, такие инновационные решения делают жилые дома в Любляне более устойчивыми и комфортными, способствуя общему снижению углеродного следа города.

"""},
{"type": "add_heading", "heading": "Результаты и перспективы: Как энергосбережение изменяет городскую среду", "level": 3},
    {"type": "add_section", "text": """Энергосбережение в современных жилых домах Любляны не только способствует снижению затрат на коммунальные услуги, но и значительно изменяет городскую среду. Внедрение энергоэффективных технологий, таких как теплоизоляция, системы рекуперации и использование возобновляемых источников энергии, приводит к созданию более комфортной и безопасной городской инфраструктуры. Результаты уже заметны: снижение выбросов углекислого газа, улучшение качества воздуха и повышение энергонезависимости жилых зданий.

Перспективы в этой области также впечатляют. Ожидается, что с развитием технологий и увеличением инвестиций в энергосберегающие проекты, города смогут не только достичь поставленных климатических целей, но и создать более устойчивую экономику. В Любляне, например, планируется внедрение «умных» сетей, которые позволят оптимизировать потребление энергии и интегрировать различные источники в единую систему.

Таким образом, энергосбережение становится не просто трендом, а необходимым условием для формирования качественной городской среды, где комфорт и экология идут рука об руку. Важно, чтобы жители и власти продолжали активно сотрудничать, создавая условия для дальнейших преобразований, которые сделают Любляну образцом для других городов."""},

    {"type": "add_heading", "heading": "ADVISER LLC", "level": 2, "transposition": False},
    {"type": "link_selection", "url": "https://vnz.su/", "text_url": "LC"},

    # ═════════ МОСКВА ═══════════════════════════════════════
    {"type": "add_heading", "heading": "МОСКВА, РОССИЯ", "level": 3},

    # телефоны
    {"type": "add_section", "text": "Телефон: +79100007020", "transposition": False},
    {"type": "link_selection", "url": "tel:+79100007020", "text_url": "+79100007020", "transposition": False},
    {"type": "add_section", "text": ", +74959917020", "transposition": False},
    {"type": "link_selection", "url": "tel:+74959917020", "text_url": "+74959917020", "transposition": False},
    {"type": "add_section", "text": ", +74959919920", "transposition": False},
    {"type": "link_selection", "url": "tel:+74959919920", "text_url": "+74959919920"},

    # мессенджеры
    {"type": "add_section", "text": "➽ Viber", "transposition": False},
    {"type": "link_selection",
     "url": "https://dzen.ru/away?to=http%3A%2F%2Fviber%2Fchat%3Fnumber",
     "text_url": "Viber"},
    {"type": "add_section", "text": "➽ WhatsApp", "transposition": False},
    {"type": "link_selection",
     "url": "https://dzen.ru/away?to=https%3A%2F%2Fapi.whatsapp.com%2Fsend%3Fphone%3D79100007020",
     "text_url": "WhatsApp"},
    {"type": "add_section", "text": "➽ Telegram", "transposition": False},
    {"type": "link_selection",
     "url": "https://dzen.ru/away?to=https%3A%2F%2Ft.me%2FAAAAAdviser",
     "text_url": "Telegram"},

    # почта и адрес
    {"type": "add_section", "text": "E-mail: info@vnz.su", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.su", "text_url": "info@vnz.su"},
    {"type": "add_section",
     "text": "Адрес: Восток, Башня Федерация, Пресненская наб., 12, этаж 19, Москва, 123100"},

    # ═════════ САНКТ-ПЕТЕРБУРГ ═══════════════════════════════
    {"type": "add_heading", "heading": "САНКТ-ПЕТЕРБУРГ, РОССИЯ", "level": 3},
    {"type": "add_section", "text": "Телефон: +79859917020", "transposition": False},
    {"type": "link_selection", "url": "tel:+79859917020", "text_url": "+79859917020"},
    {"type": "add_section", "text": "E-mail: info@vnz.su", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.su", "text_url": "info@vnz.su"},
    {"type": "add_section", "text": "Адрес: ул. Марата 1/71, Санкт-Петербург"},

    # ═════════ ДУБАЙ ════════════════════════════════════════
    {"type": "add_heading", "heading": "ДУБАЙ, ОАЭ", "level": 3},
    {"type": "add_section", "text": "Телефон: +971528572159", "transposition": False},
    {"type": "link_selection", "url": "tel:+971528572159", "text_url": "+971528572159"},
    {"type": "add_section", "text": "E-mail: info@vnz.bz", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.bz", "text_url": "info@vnz.bz"},
    {"type": "add_section",
     "text": "Адрес: Level 20, 48 Burj Gate Tower, Dubai, UAE"},

    # ═════════ ВИНИЦА ═══════════════════════════════════════
    {"type": "add_heading", "heading": "ВИНИЦА, СЛОВЕНИЯ", "level": 3},
    {"type": "add_section", "text": "Телефон: +38670436671", "transposition": False},
    {"type": "link_selection", "url": "tel:+38670436671", "text_url": "+38670436671"},
    {"type": "add_section", "text": "E-mail: info@vnz.bz", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.bz", "text_url": "info@vnz.bz"},
    {"type": "add_section", "text": "Адрес: Viniški grad, 15, Vinica, Slovenia"},

    # ═════════ ЛЮБЛЯНА ══════════════════════════════════════
    {"type": "add_heading", "heading": "ЛЮБЛЯНА, СЛОВЕНИЯ", "level": 3},
    {"type": "add_section", "text": "Телефон: +38664177151", "transposition": False},
    {"type": "link_selection", "url": "tel:+38664177151", "text_url": "+38664177151"},
    {"type": "add_section", "text": "E-mail: info@vnz.bz", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.bz", "text_url": "info@vnz.bz"},
    {"type": "add_section",
     "text": "Адрес: Vošnjakova ulica 131000 Ljubljana, Slovenia"},

    # ═════════ ЛОНДОН ═══════════════════════════════════════
    {"type": "add_heading", "heading": "ЛОНДОН, ВЕЛИКОБРИТАНИЯ", "level": 3},
    {"type": "add_section", "text": "Телефон: +442045718795", "transposition": False},
    {"type": "link_selection", "url": "tel:+442045718795", "text_url": "+442045718795"},
    {"type": "add_section", "text": "E-mail: info@vnz.bz", "transposition": False},
    {"type": "link_selection", "url": "mailto:info@vnz.bz", "text_url": "info@vnz.bz"},
    {"type": "add_section",
     "text": "Адрес: Canary Wharf, 30 Churchill Pl, London E14 5RE, United Kingdom"},
    {"type": "publish"}
]


async def main():
    page, browser, playwright = await authorize_and_get_page()
    try:
        log.info("Авторизация прошла успешно")
        page = await open_studio(page, name_account="VNZ.SU ВТОРОЕ ГРАЖДАНСТВО, ИММИГРАЦИЯ И ЭМИГРАЦИЯ")
        await run_recipe(page, RECIPE)
    except Exception as e:
        log.critical("Сбой при публикации: %s", e)
    finally:
        input("Напишите enter для окончания работы")
        if browser:
            await browser.close()
            log.info("Браузер закрыт")
        await playwright.stop()
        log.info("Playwright остановлен")

# ── запуск при старте скрипта ───────────────────────────────────────
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        log.critical("Необработанная ошибка: %s", e)
        raise
