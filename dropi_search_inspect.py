# Inspeciona o campo de busca do Dropi e testa keyword search
import json, logging
logging.basicConfig(level=logging.WARNING)
from playwright.sync_api import sync_playwright

KEYWORD = "mop"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False, slow_mo=60)  # visivel para debug
    ctx = browser.new_context(
        storage_state=json.loads(open("dropi_session.json", encoding="utf-8").read()),
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.new_page()

    # Navega para o marketplace
    page.goto("https://app.dropi.com.br/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)
    page.goto("https://app.dropi.com.br/marketplace/importar")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    # Descobre inputs de busca
    inputs = page.evaluate("""() => {
        const inputs = document.querySelectorAll('input');
        return Array.from(inputs).map(i => ({
            type: i.type,
            placeholder: i.placeholder,
            name: i.name,
            id: i.id,
            className: i.className.substring(0, 80),
        }));
    }""")
    print(f"\n=== {len(inputs)} inputs encontrados ===")
    for inp in inputs:
        print(f"  type={inp['type']} placeholder='{inp['placeholder']}' id='{inp['id']}' class='{inp['className'][:50]}'")

    # Tenta URL com parametro de busca
    print(f"\n=== Testando URL com ?q={KEYWORD} ===")
    page.goto(f"https://app.dropi.com.br/marketplace/importar?q={KEYWORD}")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)
    count = page.locator("div.card-marketplace").count()
    print(f"  ?q={KEYWORD}: {count} cards encontrados")
    page.screenshot(path=f"dropi_search_q_{KEYWORD}.png")

    # Tenta ?search=
    page.goto(f"https://app.dropi.com.br/marketplace/importar?search={KEYWORD}")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)
    count2 = page.locator("div.card-marketplace").count()
    print(f"  ?search={KEYWORD}: {count2} cards encontrados")
    page.screenshot(path=f"dropi_search_keyword_{KEYWORD}.png")

    # Volta ao marketplace e tenta digitar no input de busca
    page.goto("https://app.dropi.com.br/marketplace/importar")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    search_selectors = [
        "input[type='search']",
        "input[placeholder*='busca' i]",
        "input[placeholder*='pesquisar' i]",
        "input[placeholder*='search' i]",
        "input[placeholder*='produto' i]",
        "input[placeholder*='filtrar' i]",
        "[class*='search'] input",
        "[class*='Search'] input",
        "[class*='busca'] input",
    ]

    found_search = False
    for sel in search_selectors:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1000):
                print(f"\n=== Input de busca encontrado: '{sel}' ===")
                el.fill(KEYWORD)
                page.wait_for_timeout(1000)
                el.press("Enter")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
                count3 = page.locator("div.card-marketplace").count()
                print(f"  Digitando '{KEYWORD}' + Enter: {count3} cards")
                page.screenshot(path=f"dropi_typed_{KEYWORD}.png")
                found_search = True
                break
        except Exception:
            pass

    if not found_search:
        print("\n[!] Campo de busca nao encontrado por seletor automatico")
        print("    Screenshot salvo: dropi_search_q_mop.png e dropi_search_keyword_mop.png")

    print("\nPressione Ctrl+C ou feche o browser para encerrar")
    input("Pressione Enter para fechar...")
    browser.close()
