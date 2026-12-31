#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""직접 넣은 도시별 배경 사진 (city_photos.py): PC 폴더 → 보관함 올리기, 오래 안 쓴 것부터 돌려쓰기. 네트워크 없이 돕니다."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import city_photos as cp  # noqa: E402


class FakeStore:
    def __init__(self):
        self.files, self.buckets = {}, 0

    def ensure_bucket(self):
        self.buckets += 1

    def names(self, arr):
        return sorted(n for n in self.files if n.startswith(arr + "/") and not n.endswith(".json"))

    def upload(self, path, data, ctype):
        self.files[path] = data

    def read_json(self, path):
        return json.loads(self.files[path]) if path in self.files else {}

    def public_url(self, path):
        return "https://x.supabase.co/storage/v1/object/public/city-photos/" + path


class CityPhotosTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        for name, val in (("FOLDER", self.root / "배경사진"), ("SYNCED", self.root / "data" / "synced.json"), ("HERE", self.root)):
            p = mock.patch.object(cp, name, val)
            p.start()
            self.addCleanup(p.stop)

    def put(self, arr, name, data=b"\xff\xd8\xffimg"):
        d = cp.local_dir(arr)
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)

    def test_folders_named_by_city(self):
        cp.make_folders()
        self.assertTrue((self.root / "배경사진" / "KIX 오사카(간사이)").is_dir())
        self.assertTrue((self.root / "배경사진" / "ICN 서울").is_dir())
        self.assertFalse((self.root / "배경사진" / "GMP 김포").exists())  # 김포는 서울 폴더를 같이 써요
        self.assertEqual(cp.local_dir("HND"), cp.local_dir("NRT"))

    def test_pc_folder_goes_to_store_once_and_rotates(self):
        st = FakeStore()
        for i in range(3):
            self.put("KIX", f"a{i}.png", b"\x89PNG" + bytes([i]))
        self.put("KIX", "memo.txt", b"x")  # 그림이 아니면 안 올려요
        out = cp.photos("KIX", want=2, st=st, now=100)
        self.assertEqual(out["count"], 3)
        self.assertEqual(st.buckets, 1)
        self.assertEqual(len([n for n in st.files if n.startswith("KIX/pc_")]), 3)
        first = [p["url"] for p in out["photos"][:2]]
        out2 = cp.photos("KIX", want=2, st=st, now=200)
        self.assertEqual(st.buckets, 1)  # 이미 올린 것은 다시 안 올려요
        self.assertNotIn(out2["photos"][0]["url"], first)  # 지난번에 안 쓴 것이 맨 앞
        self.assertEqual(sorted(p["url"] for p in out2["photos"][1:]), sorted(first))  # 바로 전에 쓴 것은 뒤로
        self.assertEqual(out2["photos"][0]["src"], "own")

    def test_peek_does_not_mark_used_and_empty_city(self):
        st = FakeStore()
        self.assertEqual(cp.photos("FUK", st=st)["photos"], [])
        self.put("FUK", "x.jpg")
        cp.photos("FUK", st=st, use=False)
        self.assertNotIn("used/FUK.json", st.files)
        with self.assertRaises(ValueError):
            cp.photos("XXX", st=st)

    def test_without_store_uses_local_folder(self):
        self.put("OKA", "b.jpg")
        self.put("OKA", "a.jpg")
        with mock.patch.object(cp, "store", return_value=None):
            out = cp.photos("OKA", want=1, now=1)
            first = out["photos"][0]["url"]
            self.assertEqual(sorted(p["url"] for p in out["photos"]), ["/api/city_photo/OKA/a.jpg", "/api/city_photo/OKA/b.jpg"])
            out = cp.photos("OKA", want=1, now=2)
            self.assertNotEqual(out["photos"][0]["url"], first)  # 바로 전에 쓴 것은 다음 영상에 안 나와요
        self.assertEqual(cp.read_local("OKA", "a.jpg")[1], "image/jpeg")
        self.assertIsNone(cp.read_local("OKA", "../x.jpg"))

    def test_rotation_is_random_but_skips_last_used(self):
        import random
        names = [f"KIX/{i}.jpg" for i in range(8)]
        firsts = set()
        for seed in range(20):
            order, keep = cp.rotate(names, {}, 5, 1, random.Random(seed))
            firsts.add(order[0])
        self.assertGreater(len(firsts), 3)  # 매번 같은 순서가 아니에요
        used = {n: 5 for n in names[:5]}
        used.update({n: 1 for n in names[5:]})
        order, _ = cp.rotate(names, used, 5, 9, random.Random(1))
        self.assertEqual(set(order[:3]), set(names[5:]))  # 바로 전(5)에 쓴 것은 뒤로

    def test_generate_puts_at_most_five_into_store(self):
        st, prompts = FakeStore(), []
        def gen(key, text, cfg):
            prompts.append(text)
            return b"\xff\xd8\xff" + str(len(prompts)).encode()
        got = cp.generate("kix", 9, cfg={"openai_api_key": "sk-x"}, st=st, gen=gen, out=lambda *_: None)
        self.assertEqual((len(got), len(prompts), st.buckets), (5, 5, 1))
        self.assertTrue(all(n.startswith("KIX/api_") for n in got))
        self.assertTrue(all("no brand logos" in t for t in prompts))
        self.assertIn("Kuromon", prompts[4])
        self.assertNotIn("golden hour", prompts[0])  # 밤 장면에 시간대를 덧붙이지 않아요
        self.assertEqual(cp.photos("KIX", st=st, use=False)["count"], 5)
        with self.assertRaises(LookupError):
            cp.generate("KIX", 1, cfg={}, st=st, gen=gen)

    def test_fill_all_skips_full_cities_and_shares_same_city(self):
        st, n = FakeStore(), [0]
        def gen(key, text, cfg):
            n[0] += 1
            return b"\xff\xd8\xff" + str(n[0]).encode()
        for i in range(5):
            st.files[f"KIX/{i}.jpg"] = b"x"
        st.files["FUK/0.jpg"] = b"x"
        rows = {a: (have, need) for a, _, have, need in cp.plan(st)}
        self.assertEqual((rows["KIX"], rows["FUK"]), ((5, 0), (1, 4)))
        self.assertNotIn("HND", rows)
        self.assertNotIn("GMP", rows)
        total = sum(r[1] for r in rows.values())
        self.assertEqual(len(rows), 23)  # 일본·한국 22곳 + 비엔티안
        made = cp.generate_all(cfg={"openai_api_key": "sk-x"}, st=st, gen=gen, out=lambda *_: None)
        self.assertEqual((made, n[0]), (total, total))
        self.assertTrue(all(c["count"] >= 5 for c in cp.counts(st=st)))
        self.assertEqual(cp.photos("HND", st=st, use=False)["count"], 5)  # 하네다는 도쿄 사진을 써요

    def test_counts(self):
        st = FakeStore()
        self.put("NGO", "a.webp")
        got = {c["arr"]: c["count"] for c in cp.counts(st=st)}
        self.assertEqual((got["NGO"], got["KIX"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
