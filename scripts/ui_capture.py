"""Photograph the Argo CD web UI while a run happens.

Used by scripts/record_e2e.sh: it opens the UI in a headless Chrome, takes a screenshot every
fraction of a second (identical frames are dropped, so a quiet screen costs nothing) and stops
when the stop file appears. The UI is read anonymously and read-only, so no password exists to
be shown.

Two screens: the application list while Argo CD creates and syncs both environments, then the
production application's resource tree once ``<signals>/healthy`` exists, where pods appear and
disappear as drift is undone and a Git change is applied.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

VIEWPORT = {"width": 1600, "height": 900}
INTERVAL_SECONDS = 0.4
# Let the list show both environments Healthy before switching to the resource tree.
SETTLE_SECONDS = 4

# Argo CD prints the commit author next to the revision. A recording is for sharing, so any email
# address that reaches the page is replaced before it is painted.
HIDE_EMAILS = """
(() => {
  const email = /[\\w.+-]+@[\\w-]+\\.[\\w.-]+/g;
  const scrub = () => {
    if (!document.body) return;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const hidden = node.nodeValue.replace(email, "email hidden");
      if (hidden !== node.nodeValue) node.nodeValue = hidden;
    }
  };
  new MutationObserver(scrub).observe(document, {
    childList: true, subtree: true, characterData: true,
  });
})();
"""


def capture(url: str, out: Path, signals: Path, stop_file: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    saved = 0
    last_digest = ""
    on_detail = False
    healthy_since = None
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        context = browser.new_context(viewport=VIEWPORT, ignore_https_errors=True)
        context.add_init_script(HIDE_EMAILS)
        page = context.new_page()
        while not stop_file.exists():
            try:
                if healthy_since is None and (signals / "healthy").exists():
                    healthy_since = time.monotonic()
                if (
                    not on_detail
                    and healthy_since
                    and time.monotonic() - healthy_since > SETTLE_SECONDS
                ):
                    (out / "apps-healthy.png").write_bytes(page.screenshot())
                    page.goto(f"{url}/applications/argocd/sample-api-prod?view=tree")
                    # Fold the side menu so the whole tree, pods included, fits the screen.
                    page.mouse.click(190, 40)
                    on_detail = True
                elif page.url in ("", "about:blank"):
                    page.goto(f"{url}/applications")
                png = page.screenshot()
            except Error as error:  # The server may not be up yet, or a page is navigating.
                print(f"retrying: {str(error).splitlines()[0]}", file=sys.stderr)
                time.sleep(1)
                continue
            digest = hashlib.sha256(png).hexdigest()
            if digest != last_digest:
                millis = int((time.monotonic() - started) * 1000)
                (out / f"ui-{millis:08d}.png").write_bytes(png)
                saved += 1
                last_digest = digest
            time.sleep(INTERVAL_SECONDS)
        browser.close()
    print(f"saved {saved} frames")
    return 0 if saved else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="base URL of the Argo CD UI")
    parser.add_argument("--out", type=Path, required=True, help="folder for ui-<ms>.png")
    parser.add_argument("--signals", type=Path, required=True, help="folder the story touches")
    parser.add_argument("--stop-file", type=Path, required=True, help="stop when it exists")
    args = parser.parse_args(argv)
    return capture(args.url, args.out, args.signals, args.stop_file)


if __name__ == "__main__":
    sys.exit(main())
