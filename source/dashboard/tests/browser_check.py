"""End-to-end demo checks. Start the local server before running this file.

Uses the existing Chrome installation, no Playwright browser download required.
"""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "test-results"
OUTPUT.mkdir(exist_ok=True)
errors = []
simulate_offline = False


def screenshot(page, filename):
    page.locator("#toasts").evaluate("element => element.replaceChildren()")
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUTPUT / filename),full_page=True)

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    context = browser.new_context(viewport={"width":1440,"height":1050},device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.on("console",lambda message:errors.append(message.text) if message.type == "error" and not simulate_offline else None)
    page.goto("http://127.0.0.1:8000",wait_until="networkidle")
    expect(page.locator("h1")).to_have_text("Tổng quan hệ thống")
    expect(page.locator("#connection-banner")).to_be_hidden()
    page.wait_for_function("window.Chart && Object.keys(Chart.instances).length > 0")
    expect(page.locator('.board-metric')).to_have_count(8)
    assert 'Be Vietnam Pro' in page.locator('body').evaluate('el=>getComputedStyle(el).fontFamily')
    # The overview is locked to one desktop screen: no page scroll.
    assert page.evaluate("document.documentElement.scrollHeight <= window.innerHeight + 1")
    page.locator('[data-trend="room1:temperature"]').focus()
    before = page.evaluate("import('/js/config.js').then(m=>m.store.lastUpdate)")
    page.wait_for_timeout(4500)
    assert page.locator('[data-reading="room1:temperature"]').first.inner_text() != "—"
    assert page.evaluate("import('/js/config.js').then(m=>m.store.lastUpdate)") > before
    expect(page.locator('[data-trend="room1:temperature"]')).to_be_focused()
    assert not page.locator('[data-reading="room1:humidity"]').first.evaluate("el=>el.closest('.room-metric').classList.contains('is-warning')")
    assert page.evaluate("(()=>{const c=Object.values(Chart.instances)[0];return c.getDatasetMeta(0).data.at(-1).x >= c.chartArea.right-2})()")
    # Exercise the complete sliding window, including duplicate minute labels.
    assert page.evaluate("""async()=>{
      const {updateLiveCharts}=await import('/js/charts.js');
      const {store}=await import('/js/config.js');
      const room={...store.rooms[0]};
      Object.values(Chart.instances)[0].$gap=0;
      for(let n=0;n<125;n++){
        room.updated_at=new Date(Date.now()+n*2000).toISOString();
        updateLiveCharts([room]);
      }
      const chart=Object.values(Chart.instances)[0];
      return chart.data.labels.length===120 && chart.getDatasetMeta(0)._parsed.every((point,i)=>point.x===i);
    }""")
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(600)
    screenshot(page,"dashboard-desktop.png")
    page.locator('[data-trend="room2:noise"]').click()
    page.wait_for_function("(()=>{const c=Object.values(Chart.instances)[0];return c.$liveRoom==='room2'&&c.$keys[0]==='noise'})()")
    expect(page.locator('[data-trend="room2:noise"]')).to_have_attribute('aria-pressed','true')
    expect(page.locator('[data-trend="room1:temperature"]')).to_have_attribute('aria-pressed','false')
    page.locator('[data-trend="room1:temperature"]').click()
    page.wait_for_function("Object.values(Chart.instances)[0].$liveRoom === 'room1'")

    page.locator('[data-nav="rooms"]').click()
    expect(page.locator("h1")).to_have_text("Phòng học")
    assert page.locator(".room-card").count() == 2
    page.locator('.room-card a.text-link').first.click()
    expect(page.locator(".plan-marker")).to_have_count(9)
    page.locator('[data-device="temperature"]').click()
    expect(page.locator("#device-panel h2")).to_have_text("Nhiệt độ & độ ẩm")
    expect(page.locator("#device-panel [data-reading]")).to_have_count(2)
    page.locator('[data-device="relay1"]').click()
    relay = page.locator('[data-control="room1:relay1"]')
    initial = relay.is_checked()
    # The transparent native input sits over the styled track for accessibility.
    relay.click()
    expect(relay).to_be_checked(checked=not initial)
    expect(page.locator('[data-command-status="room1:relay1"]')).to_contain_text("ESP32 đã xác nhận")
    # AUTO locks both light switches until the user picks MANUAL again.
    page.locator('[data-mode="room1:auto"]').click()
    expect(page.locator('[data-mode="room1:auto"]')).to_have_attribute("aria-pressed", "true")
    expect(relay).to_be_disabled()
    page.locator('[data-mode="room1:manual"]').click()
    expect(relay).to_be_enabled()
    screenshot(page,"room-floor-plan.png")
    page.locator('[data-device="speaker"]').click()
    page.locator('[data-speaker="room1"]').click()
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.locator('#confirm-dialog button[value="confirm"]').click()
    expect(page.locator('[data-speaker="room1"]')).to_contain_text("Đã phát cảnh báo")

    page.locator('a[href="#room/room1/devices"]').click()
    expect(page.locator(".device-tile")).to_have_count(9)
    page.locator('a[href="#room/room1/charts"]').click()
    expect(page.locator("canvas")).to_have_count(5)
    page.wait_for_function("Object.keys(Chart.instances).length === 5")
    page.locator('a[href="#room/room1/history"]').click()
    expect(page.locator("#filter-room")).to_have_value("room1")
    expect(page.locator(".history-summary-card")).to_have_count(5)
    page.locator('a[href="#room/room1/camera"]').click()
    expect(page.locator("#camera-feed")).to_have_attribute("data-camera-room","room1")
    page.locator('[data-room-nav="room2"]').click()
    expect(page.locator("h1")).to_contain_text("Phòng 2")

    page.locator('[data-nav="camera"]').click()
    expect(page.locator("h1")).to_have_text("Camera & AI")
    page.locator("#ai-overlay").uncheck()
    expect(page.locator(".ai-boxes")).to_be_hidden()
    page.locator("#ai-overlay").check()
    page.locator("#camera-fullscreen").click()
    page.wait_for_function("document.fullscreenElement !== null")
    page.evaluate("document.exitFullscreen()")
    page.select_option("#video-quality","1080p")
    with page.expect_download() as event:
        page.locator("#capture-image").click()
    download = event.value
    assert download.suggested_filename.endswith(".png")
    screenshot(page,"camera-ai.png")
    page.select_option("#camera-room","room2")
    expect(page.locator("#camera-feed")).to_have_attribute("data-camera-room","room2")

    page.locator('[data-nav="history"]').click()
    expect(page.locator(".history-summary-card")).to_have_count(5)
    expect(page.locator("tbody tr").first).to_be_visible()
    page.select_option("#filter-room","room2")
    page.select_option("#filter-sensor","noise")
    page.select_option("#filter-range","7d")
    page.locator("#apply-filters").click()
    expect(page.locator("canvas")).to_have_count(1)
    expect(page.locator("tbody tr").first).to_contain_text("Phòng 2")
    old = page.locator("tbody tr").first.inner_text()
    page.locator("#next-page").click()
    expect(page.locator("tbody tr").first).not_to_have_text(old)
    with page.expect_download() as event:
        page.locator("#export-csv").click()
    assert event.value.suggested_filename.endswith(".csv")
    expect(page.locator("#connection-banner")).to_be_hidden()
    page.wait_for_timeout(2200)
    assert page.evaluate("import('/js/config.js').then(m=>m.store.connected)")
    screenshot(page,"history.png")
    current_date = page.locator("#filter-date").input_value()
    page.locator("#filter-date").fill("2000-01-01")
    page.locator("#apply-filters").click()
    expect(page.locator("#history-results .empty-state")).to_be_visible()
    page.locator("#filter-date").fill(current_date)
    page.locator("#apply-filters").click()
    expect(page.locator("canvas")).to_have_count(1)

    page.locator('[data-nav="alerts"]').click()
    resolve = page.locator("[data-resolve]")
    if resolve.count():
        resolve.first.click()
        expect(page.locator(".app-toast").last).to_contain_text("Đã xác nhận")
    page.select_option("#alerts-status","resolved")
    assert page.locator(".resolved-check").count() > 0
    screenshot(page,"alerts.png")

    page.locator('[data-nav="settings"]').click()
    noise = page.locator("#threshold-noise")
    original = noise.input_value()
    noise.fill("70")
    page.locator("#save-settings").click()
    expect(page.locator("#settings-save-info")).to_contain_text("Đã lưu lúc")
    page.reload(wait_until="networkidle")
    expect(page.locator("#threshold-noise")).to_have_value("70")
    page.locator("#threshold-noise").fill(original)
    page.locator("#save-settings").click()
    for tab in ("rooms","system","camera","thresholds"):
        page.locator('[data-settings-tab="'+tab+'"]').click()
        expect(page.locator("#settings-content")).not_to_be_empty()
    screenshot(page,"settings.png")

    for width,height,label in ((1366,768,"desktop-1366"),(1024,768,"tablet-landscape"),(768,1024,"tablet-portrait"),(390,844,"mobile")):
        page.set_viewport_size({"width":width,"height":height})
        page.goto("http://127.0.0.1:8000/#dashboard",wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label+" overflows"
        screenshot(page,label+".png")
    page.locator("#menu-toggle").click()
    expect(page.locator("#sidebar")).to_be_in_viewport()
    page.locator('[data-nav="rooms"]').click()
    expect(page.locator("h1")).to_have_text("Phòng học")
    page.locator('.room-card a.text-link').first.click()
    expect(page.locator(".plan-marker")).to_have_count(9)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    screenshot(page,"room-mobile.png")

    # Network interruption is recoverable and disables device controls.
    simulate_offline = True
    context.set_offline(True)
    expect(page.locator("#connection-banner")).to_be_visible(timeout=10000)
    expect(page.locator("[data-control]")).to_be_disabled()
    context.set_offline(False)
    expect(page.locator("#connection-banner")).to_be_hidden(timeout=20000)
    browser.close()

assert not errors, json.dumps(errors,ensure_ascii=False)
print("PASS: navigation, realtime, markers, relay ACK, speaker, camera capture, history/CSV, alerts, settings, responsive, reconnect; zero console errors")
