"""Offline checks for the archive fixes (ordering / completeness / stale URLs)."""
import io
import os
import sqlite3
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

stub = types.ModuleType("src.api.webvpn")
stub.WebVPNSession = object
stub.get_vpn_url = lambda u: u
sys.modules["src.api.webvpn"] = stub

from PIL import Image
from pptx import Presentation

from src.pipeline import archive
from src.pipeline import ppt_exporter
from src.runtime import config
from src.api import icourse


class FakeDB:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE courses (course_id TEXT PRIMARY KEY, title TEXT, teacher TEXT);
            CREATE TABLE lectures (sub_id TEXT PRIMARY KEY, course_id TEXT, sub_title TEXT,
                                   date TEXT, summary TEXT);
            CREATE TABLE ppt_pages (sub_id TEXT, page_num INTEGER, created_sec INTEGER,
                                    pptimgurl TEXT, text TEXT, ocr_status TEXT, dhash TEXT,
                                    PRIMARY KEY (sub_id, page_num));
        """)

    def get_ppt_export_pages(self, sub_id):
        rows = self.conn.execute(
            "SELECT page_num, created_sec, pptimgurl, text FROM ppt_pages "
            "WHERE sub_id=? AND ocr_status='done' ORDER BY created_sec", (sub_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def test_order_and_missing():
    db = FakeDB()
    db.conn.execute("INSERT INTO courses VALUES ('c1','综合英语','顾乡')")
    lectures = [
        ("744544", "2026-11-11第8-9节", "2026-11-11", "s1"),
        ("745539", "2026-12-16第8-9节", "2026-12-16", "s2"),
        ("746999", "2026-10-10第8-9节", "2026-10-10", "s3"),
        ("747000", "2026-09-09第8-9节", "2026-09-09", None),
    ]
    for sub_id, title, date, summary in lectures:
        db.conn.execute("INSERT INTO lectures VALUES (?,?,?,?,?)",
                        (sub_id, "c1", title, date, summary))
    rows = archive.course_lectures(db, "c1")
    dates = [r["sub_title"][:10] for r in rows]
    assert dates == ["2026-09-09", "2026-10-10", "2026-11-11", "2026-12-16"], dates
    md = archive.build_course_markdown("综合英语", "顾乡", rows)
    assert md.index("2026-09-09") < md.index("2026-10-10") < md.index("2026-11-11") < md.index("2026-12-16")
    assert "暂无总结" in md, "missing lecture should keep a placeholder section"
    head = [l for l in md.splitlines() if l.startswith("## ")]
    assert len(head) == 4, head
    print("PASS chronological order", dates)
    print("PASS missing-summary lecture keeps a placeholder section")


def test_stale_url_refresh():
    db = FakeDB()
    db.conn.execute("INSERT INTO lectures VALUES ('sub1','c1','2026-09-09第1-3节','2026-09-09','x')")
    db.conn.execute("INSERT INTO ppt_pages VALUES ('sub1',1,0,'old-1','t1','done','h')")
    db.conn.execute("INSERT INTO ppt_pages VALUES ('sub1',2,30,'old-2','t2','done','h')")

    def png():
        im = Image.new("RGB", (400, 225), (20, 80, 140))
        b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()

    fresh_img = png()
    calls = []

    def fake_download(client, item):
        calls.append(item["pptimgurl"])
        if item["pptimgurl"].startswith("old-"):
            return b"<html>URL expired</html>"
        return fresh_img

    old_download = icourse.download_ppt_image
    icourse.download_ppt_image = fake_download

    class Client:
        def get_ppt_list(self, course_id, sub_id):
            assert course_id == "c1" and sub_id == "sub1"
            return [
                {"created_sec": 0, "pptimgurl": "fresh-1"},
                {"created_sec": 30, "pptimgurl": "fresh-2"},
            ]

    tmp = os.path.join(ROOT, "data", "ppt_export")
    os.makedirs(tmp, exist_ok=True)
    old_dir = config.PPT_EXPORT_DIR
    config.PPT_EXPORT_DIR = tmp
    try:
        path = ppt_exporter.build_lecture_pptx(
            Client(), db, "sub1", "课", "2026-09-09第1-3节", "2026-09-09")
        assert path and os.path.exists(path), "deck not built"
        prs = Presentation(path)
        assert len(prs.slides) == 3, len(prs.slides)
        assert "fresh-1" in calls and "fresh-2" in calls, calls
        print("PASS stale screenshot URLs refreshed from API and deck rebuilt")
    finally:
        icourse.download_ppt_image = old_download
        config.PPT_EXPORT_DIR = old_dir
        ppt_exporter.cleanup_exports()
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_order_and_missing()
    test_stale_url_refresh()
    print("ALL ARCHIVE FIX TESTS PASSED")
