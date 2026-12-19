"""Check repository documentation offline, including archived evidence."""
from pathlib import Path
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ARCHIVE = DOCS / "archive"
MAIN = "https://github.com/sxba-04/llm-agent-security-lab/blob/main/"


def local_targets(page: Path):
    """Read inline Markdown destinations, including main links in the Wiki sources."""
    for tail in page.read_text(encoding="utf-8").split("](")[1:]:
        link = tail.partition(")")[0]
        base = ROOT if link.startswith(MAIN) else page.parent
        url = urlsplit(link.removeprefix(MAIN))
        if url.path and not url.scheme and not url.netloc:
            yield (base / unquote(url.path)).resolve()


class DocumentationLinksTests(unittest.TestCase):
    def test_local_link_destinations_exist(self):
        pages = set(ROOT.glob("*.md"))
        for directory in (DOCS, ROOT / "cases", ROOT / ".github"):
            pages.update(directory.rglob("*.md"))
        for page in sorted(pages):
            for target in local_targets(page):
                with self.subTest(page=page.relative_to(ROOT), target=target):
                    self.assertTrue(target.is_relative_to(ROOT) and target.exists())

    def test_archive_index_reaches_every_report_and_data_file(self):
        pending = {ARCHIVE / "README.md"}
        visited = set()
        while pending:
            page = pending.pop()
            visited.add(page)
            if page.suffix == ".md":
                pending.update(target for target in local_targets(page)
                               if target.is_relative_to(ARCHIVE) and target not in visited)
        evidence = {path for path in ARCHIVE.rglob("*") if path.suffix in {".md", ".json"}}
        self.assertEqual(evidence - visited, set())
