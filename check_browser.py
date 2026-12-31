"""Optional end-to-end checks. Run with Playwright and a Chromium browser installed."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=["chrome", "msedge"])
    parser.add_argument("--screenshot", action="store_true")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    url = (base / "docs" / "index.html").as_uri()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for width, height in ((1390, 980), (390, 844), (320, 680)):
            page = browser.new_page(viewport={"width": width, "height": height})
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(url)
            if args.screenshot and width == 1390:
                page.screenshot(path=str(base / "docs" / "preview.png"))
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            for model in ["boosted", "ramp", "weekly"]:
                page.select_option("#method", model)
                for cutoff in ["0.975", "0.99", "0.995"]:
                    page.select_option("#level", cutoff)
                    assert page.locator(".entry").count() == int(page.inner_text("#count"))
                    page.locator(".entry").nth(1).click()
                    assert "Alert" in page.inner_text("#reading")
            page.select_option("#window", "168")
            page.locator("#scrub").press("End")
            assert page.locator("#scrub").input_value() == page.locator("#scrub").get_attribute("max")
            page.select_option("#shock", "1000")
            assert "1,000 MWh" in page.inner_text("#sample")
            page.select_option("#order", "longest")
            for i in range(12):
                page.select_option("#month", str(i))
                assert page.locator("polyline").count() == 2
            assert not errors, errors
            print(f"{width} x {height}: passed")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
