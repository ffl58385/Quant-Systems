"""Regenerate the self-contained page from reviewed local sources."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent

def compile_desk():
    src = ROOT / "src"
    html = (src / "desk.html").read_text(encoding="utf-8")
    markets = json.loads((ROOT / "instruments.json").read_text(encoding="utf-8"))
    blocks = {
        "MARKETS": json.dumps(markets, separators=(",", ":")).replace("<", r"\u003c"),
        "ENGINE": (src / "engine.js").read_text(encoding="utf-8"),
        "UI": (src / "ui.js").read_text(encoding="utf-8"),
        "STYLE": (src / "desk.css").read_text(encoding="utf-8")
    }
    for name, content in blocks.items():
        tag = "/*" + name + "*/"
        assert html.count(tag) == 1
        html = html.replace(tag, content)
    return html

if __name__ == "__main__":
    (ROOT / "AXIOM_Maker_V48.html").write_text(compile_desk(), encoding="utf-8")

