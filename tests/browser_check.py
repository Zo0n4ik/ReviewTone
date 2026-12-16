"""Run against an isolated test database. Produces screenshots and browser QA JSON."""

import json, os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
out = root / "docs/qa/browser"
out.mkdir(parents=True, exist_ok=True)
base = os.environ.get("REVIEWTONE_TEST_URL", "http://127.0.0.1:5050")
results = []
errors = []
external = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page(
        viewport={"width": 1440, "height": 900}, accept_downloads=True
    )
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: external.append(r.url) if not r.url.startswith(base) else None,
    )
    page.goto(base + "/import")
    page.locator("input[type=file]").set_input_files(
        root / "data/demo/reviews_synthetic.csv"
    )
    page.get_by_role("button", name="Загрузить и посмотреть").click()
    page.wait_for_url("**/import?import_id=*")
    page.get_by_role("button", name="Подтвердить сопоставление").click()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="Начать анализ", exact=True).click()
    expect(page.locator("#progress-label")).to_contain_text("24 / 24", timeout=30000)
    page.wait_for_load_state("networkidle")
    assert (
        "Добавлено: 24" in page.locator("#import-counts").inner_text()
        or "Дубли: 24" in page.locator("#import-counts").inner_text()
    )
    import_url = page.url
    page.goto(base + "/reviews")
    page.get_by_role("searchbox").fill("КУРТКА")
    page.get_by_role("button", name="Применить").click()
    page.wait_for_load_state("networkidle")
    assert (
        "Куртка" in page.locator("tbody").inner_text()
        or "куртка" in page.locator("tbody").inner_text()
    )
    page.locator(".review-link").first.click()
    page.locator("#review-detail select[name=label]").select_option("neutral")
    page.locator("#review-detail input[name=reason]").fill(
        "Проверка сохранения в браузере"
    )
    page.get_by_role("button", name="Сохранить исправление").click()
    page.wait_for_load_state("networkidle")
    page.reload()
    assert "Ручная оценка" in page.locator("#review-detail").inner_text()
    page.goto(base + "/issues")
    page.locator("select[name=status]").select_option(label="В работе")
    page.get_by_role("button", name="Сохранить", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.reload()
    assert page.locator("select[name=status]").input_value() == "В работе"
    page.goto(base + "/recommendations")
    page.locator("input[name=checked]").first.check()
    page.get_by_role("button", name="Сохранить", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.reload()
    assert page.locator("input[name=checked]").first.is_checked()
    page.goto(base + "/products")
    page.locator(".compare-check").nth(0).check()
    page.locator(".compare-check").nth(1).check()
    page.get_by_role("button", name="Сравнить выбранные товары").click()
    page.wait_for_load_state("networkidle")
    assert page.get_by_role("heading", name="Сравнение товаров").is_visible()
    page.goto(base + "/ml-lab")
    page.get_by_role("tab", name="Тестирование").click()
    page.locator("textarea").fill("Ткань приятная, но размер не подошёл.")
    page.get_by_role("button", name="Классифицировать", exact=True).click()
    expect(page.locator("#prediction-result")).to_contain_text(
        "Максимальная вероятность"
    )
    page.goto(base + "/reports")
    page.get_by_label("Основные проблемы", exact=False).count() if False else None
    with page.expect_download() as dl:
        page.get_by_role("link", name="Скачать XLSX").click()
    assert dl.value.suggested_filename == "reviewtone.xlsx"
    page.locator(".report-section[value=issues]").uncheck()
    assert (
        not page.locator("#report-paper")
        .get_by_role("heading", name="Основные проблемы")
        .is_visible()
    )
    page.goto(base + "/reports/print")
    page.pdf(path=str(out / "report.pdf"), format="A4", print_background=True)
    page.goto(base + "/settings")
    page.locator("input[name=name]").fill("Демонстрационный магазин")
    page.get_by_role("button", name="Сохранить настройки").click()
    page.wait_for_load_state("networkidle")
    page.reload()
    assert page.locator("input[name=name]").input_value() == "Демонстрационный магазин"
    routes = [
        "/",
        "/import",
        "/reviews",
        "/products",
        "/issues",
        "/recommendations",
        "/reports",
        "/ml-lab",
        "/settings",
    ]
    for width, height in [
        (1672, 941),
        (1440, 900),
        (1024, 768),
        (390, 844),
        (320, 800),
    ]:
        page.set_viewport_size({"width": width, "height": height})
        for route in routes:
            response = page.goto(base + route)
            page.wait_for_load_state("networkidle")
            dims = page.evaluate(
                "({scroll:document.documentElement.scrollWidth,client:document.documentElement.clientWidth})"
            )
            name = route.strip("/") or "overview"
            ok = response.status == 200 and dims["scroll"] <= dims["client"]
            results.append(
                dict(
                    page=name,
                    width=width,
                    height=height,
                    status=response.status,
                    overflow=dims["scroll"] - dims["client"],
                    pass_check=ok,
                )
            )
            page.screenshot(path=str(out / f"{width}-{name}.png"), full_page=False)
        if width == 390:
            page.get_by_role("button", name="Меню", exact=True).click()
            assert page.get_by_role("navigation").is_visible()
            page.get_by_role("navigation").get_by_role(
                "link", name="Отзывы", exact=True
            ).click()
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/reviews?review=1")
    page.screenshot(path=str(out / "1440-review-detail.png"), full_page=True)
    page.goto(import_url)
    page.screenshot(path=str(out / "1440-import-result.png"), full_page=True)
    # Enforce offline operation: every non-local URL is blocked.
    page.route(
        "**/*",
        lambda route: (
            route.continue_() if route.request.url.startswith(base) else route.abort()
        ),
    )
    page.goto(base + "/ml-lab")
    assert page.get_by_role("heading", name="ML-лаборатория").is_visible()
    report = {
        "browser": browser.version,
        "viewports": results,
        "js_errors": errors,
        "external_requests": external,
        "interactions": "passed",
        "offline_local_resources": "passed",
    }
    (out / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False))
    browser.close()
    assert all(r["pass_check"] for r in results), "Viewport failure"
    assert not errors, errors
    assert not external, external
