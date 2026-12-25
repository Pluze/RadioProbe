"""Exercise the installed loopback panel without opening a serial port."""
import json
import os
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from radioprobe.studio import Handler, LabServer, Studio


def exercise(browser, origin, board):
    page = browser.new_page(viewport={"width": 560, "height": 420})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin + "/studio")
    page.get_by_role("link", name="Tools", exact=True).click()
    run = page.locator("#run")
    save = page.locator("#save")
    status = page.locator("#status")
    board.run.return_value = [{"type": "result", "protocol": 1, "capabilities": ["ble.scan"]}]
    run.click()
    expect(page.locator(".properties")).to_contain_text("protocol")
    page.locator("#operation").select_option("ble.scan")
    expect(save).to_be_disabled()
    name = "<b>test</b>"
    info = [{"capabilities": ["ble.scan"]}]
    board.run.side_effect = [info, [{"type": "sample", "name_hex": name.encode().hex(), "rssi_dbm": -42},
                                    {"type": "done", "status": "complete"}],
                             OSError("Unavailable"), info, [{"type": "done", "status": "complete"}]]
    run.click()
    expect(status).to_contain_text("complete")
    cell = page.get_by_text(name, exact=True)
    expect(cell).to_be_in_viewport()
    expect(page.locator("td b")).to_have_count(0)
    with page.expect_download() as event:
        save.click()
    assert json.loads(event.value.path().read_text())["frames"][0]["name"] == name
    run.click()
    expect(status).to_contain_text("Unavailable")
    expect(page.locator("tbody")).to_have_count(0)
    expect(save).to_be_disabled()
    run.click()
    expect(status).to_contain_text("No sample rows")
    for width in (390, 940):
        page.set_viewport_size({"width": width, "height": 660})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(origin+"/wifi")
    rows = [dict(type="sample", seq=i, epoch=100+i, boot=1, arp_ms=-1,
                 gateway_ms=-1, tcp_skipped=True) for i in (0,1,3)]
    rows.append(dict(type="sample", seq=4, epoch=104, boot=1, arp_ms=2,
                     host_ms=[-1,-1], tcp1_ms=10, tcp2_ms=12))
    page.locator("#pathLog").set_input_files(dict(name="test.jsonl", mimeType="text/plain",
        buffer="\n".join(map(json.dumps, rows)).encode()))
    expect(page.locator("#pathStats")).to_contain_text("3 scheduled TCP skips")
    expect(page.locator("#pathEvents tbody tr")).to_have_count(3)
    expect(page.locator("#pathEvents tbody tr").first).to_contain_text("Host TCP failed")
    expect(page.locator("#pathEvents tbody tr").last.locator("td").nth(2)).to_have_text("2")
    page.goto(origin+"/play")
    page.check("#enableDSP")
    page.locator("#shotFile").set_input_files(dict(name="bad.iq10", mimeType="application/octet-stream",
        buffer=b"IQ10broken"))
    expect(page.locator("#shotResult")).to_contain_text("invalid size")
    expect(page.locator("#shotSave")).to_be_disabled()
    page.close()
    assert not errors, errors


def main():
    with TemporaryDirectory() as directory, LabServer(("127.0.0.1", 0), Handler) as server:
        server.guard, server.receiver, server.is_lab = Lock(), None, False
        server.studio = Studio("test", directory)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch("radioprobe.tools.Device") as device, sync_playwright() as pw:
                browser = pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL"))
                try:
                    exercise(browser, f"http://127.0.0.1:{server.server_port}",
                             device.return_value.__enter__.return_value)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            worker.join()
    print("Web tools, safe rendering, export, failure and recovery passed")


if __name__ == "__main__":
    main()
