import json, logging
logging.basicConfig(level=logging.WARNING)
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    ctx = browser.new_context(
        storage_state=json.loads(open("dropi_session.json", encoding="utf-8").read()),
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.new_page()
    page.goto("https://app.dropi.com.br/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)
    page.goto("https://app.dropi.com.br/marketplace/importar")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(4000)

    result = page.evaluate(r"""() => {
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const seen = new Set();
        const found = [];
        let node;
        while (node = walker.nextNode()) {
            if (/R\$\s*[\d]/.test(node.textContent)) {
                let el = node.parentElement;
                for (let i = 0; i < 6; i++) {
                    if (!el) break;
                    const r = el.getBoundingClientRect();
                    if (r.width > 120 && r.height > 150 && !seen.has(el)) {
                        seen.add(el);
                        const img = el.querySelector("img");
                        found.push({
                            tag: el.tagName,
                            className: el.className.toString().substring(0, 120),
                            text: el.innerText.substring(0, 120).replace(/\n/g, " | "),
                            imgSrc: img ? img.src.substring(0, 80) : "",
                            w: Math.round(r.width),
                            h: Math.round(r.height),
                        });
                        break;
                    }
                    el = el.parentElement;
                }
            }
        }
        return found.slice(0, 8);
    }""")

    print(f"\n=== {len(result)} elementos com preco encontrados ===\n")
    for r in result:
        print(f"<{r['tag']}> {r['w']}x{r['h']}px")
        print(f"  class: {r['className']}")
        print(f"  texto: {r['text'][:100]}")
        print(f"  img:   {r['imgSrc']}")
        print()

    browser.close()
