"""Extract a Menzil location list from a saved public Hyperglass 1.x landing page."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path


class Page(HTMLParser):
    reading = False
    config = None

    def handle_starttag(self, tag, attrs):
        self.reading = tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__"

    def handle_data(self, data):
        if self.reading:
            self.config = json.loads(data)["props"]["appProps"]["config"]
            self.reading = False


def convert(html, base):
    page = Page()
    page.feed(html)
    config = page.config
    if not config or not config["hyperglass_version"].startswith("1."):
        raise ValueError("Expected a public Hyperglass 1.x configuration")
    queries = [key for key, item in config["queries"].items() if isinstance(item, dict) and item.get("enable")]
    return [dict(label=net["display_name"] + " · " + loc["name"], id=loc["_id"],
                 driver="hg1", base=base, vrf=vrf["_id"], queries=queries)
            for net in config["networks"] for loc in net["locations"] for vrf in loc["vrfs"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--base", default="/routers/")
    args = parser.parse_args()
    print(json.dumps(convert(args.html.read_text(encoding="utf-8"), args.base), indent=2, ensure_ascii=False))
