# -*- coding: utf-8 -*-
"""
쇼츠용 서버 기능(ElevenLabs 나레이션, Pexels 사진) 테스트. 네트워크 없이 urlopen 을 가짜로 바꿔서 돕니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import flight_ui  # noqa: E402


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ShortsServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.cfg = d / "shorts_config.json"
        self.patches = [
            mock.patch.object(flight_ui, "SHORTS_CONFIG", self.cfg),
            mock.patch.object(flight_ui, "TTS_CACHE_DIR", d / "tts_cache"),
        ]
        for p in self.patches:
            p.start()
        flight_ui._PHOTO_CACHE.clear()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def write_cfg(self, **kw):
        self.cfg.write_text(json.dumps(kw), encoding="utf-8")

    def test_no_key_means_no_elevenlabs(self):
        self.assertIsNone(flight_ui.tts_eleven("안녕하세요"))

    def test_save_key_keeps_other_settings(self):
        k = "sk_" + "a1" * 20
        self.write_cfg(elevenlabs_speed=1.1, pexels_api_key="p")
        flight_ui.save_eleven_key("  " + k + "\n")
        cfg = json.loads(flight_ui.SHORTS_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(cfg, {"elevenlabs_speed": 1.1, "pexels_api_key": "p", "elevenlabs_api_key": k})
        self.assertTrue(flight_ui.has_eleven_key())
        flight_ui.SHORTS_CONFIG.unlink()
        flight_ui.save_eleven_key(k)  # 파일이 없어도 새로 만들어요
        self.assertTrue(flight_ui.has_eleven_key())

    def test_save_key_rejects_bad_input_without_echo(self):
        for bad in ("", None, 5, "짧음", "sk_bad key with spaces 123456"):
            with self.assertRaises(ValueError) as c:
                flight_ui.save_eleven_key(bad)
            if bad:
                self.assertNotIn(str(bad), str(c.exception))
        flight_ui.SHORTS_CONFIG.write_text("{깨짐", encoding="utf-8")
        with self.assertRaises(ValueError):
            flight_ui.save_eleven_key("sk_" + "a1" * 20)
        self.assertEqual(flight_ui.SHORTS_CONFIG.read_text(encoding="utf-8"), "{깨짐")

    def test_elevenlabs_request_and_cache(self):
        self.write_cfg(elevenlabs_api_key="k-123", elevenlabs_voice_id="voice1")
        body = {"audio_base64": "QUJD", "alignment": {"characters": ["가"], "character_start_times_seconds": [0.0], "character_end_times_seconds": [0.2]}}
        seen = []

        def fake(req, timeout=None):
            seen.append(req)
            return FakeResp(json.dumps(body).encode())

        with mock.patch("urllib.request.urlopen", fake):
            a = flight_ui.tts_eleven("가")
            b = flight_ui.tts_eleven("가")  # 두 번째는 캐시에서
        self.assertEqual(len(seen), 1)
        self.assertEqual(a, b)
        self.assertEqual(a["engine"], "elevenlabs")
        self.assertEqual(a["audio_base64"], "QUJD")
        req = seen[0]
        self.assertIn("/v1/text-to-speech/voice1/with-timestamps", req.full_url)
        self.assertEqual(req.get_header("Xi-api-key"), "k-123")
        sent = json.loads(req.data)
        self.assertEqual(sent["text"], "가")
        self.assertEqual(sent["model_id"], flight_ui.ELEVEN_MODEL)
        self.assertEqual(sent["voice_settings"]["style"], 0)

    def test_elevenlabs_error_is_readable_and_hides_key(self):
        self.write_cfg(elevenlabs_api_key="secret-key")
        err = urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b'{"detail":{"status":"invalid_api_key","message":"Invalid API key"}}'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as cm:
                flight_ui.tts_eleven("가")
        msg = str(cm.exception)
        self.assertIn("401", msg)
        self.assertIn("Invalid API key", msg)
        self.assertNotIn("secret-key", msg)

    # ---- 목소리 고르기 (/api/tts 의 voice) ----
    def test_parse_voice(self):
        pv = flight_ui.parse_voice
        self.assertEqual(pv(""), ("", None))
        self.assertEqual(pv("edge:ko-KR-InJoonNeural"), ("edge", "ko-KR-InJoonNeural"))
        self.assertEqual(pv("xi:nPczCjzI2devNBz1zQrb"), ("xi", "nPczCjzI2devNBz1zQrb"))
        for bad in ("edge:ko-KR-X'/><x", "xi:../../v1/user", "xi:short", "edge:SunHi", "windows"):
            self.assertEqual(pv(bad), ("", None), bad)

    def tts_with(self, voice, eleven=None, edge=b"MP3"):
        calls = {"eleven": [], "edge": []}

        def fake_eleven(text, voice_id=None):
            calls["eleven"].append(voice_id)
            if isinstance(eleven, Exception):
                raise eleven
            return eleven

        def fake_edge(text, v="ko-KR-SunHiNeural"):
            calls["edge"].append(v)
            return edge

        flight_ui._TTS_CACHE.clear()
        with mock.patch.object(flight_ui, "tts_eleven", fake_eleven), mock.patch.object(flight_ui, "_tts_edge", fake_edge):
            return flight_ui.tts_reply("안녕", voice), calls

    def test_edge_voice_skips_elevenlabs(self):
        self.write_cfg(elevenlabs_api_key="k")
        (kind, (data, used, note)), calls = self.tts_with("edge:ko-KR-InJoonNeural", eleven={"engine": "elevenlabs"})
        self.assertEqual((kind, data, used, note), ("audio", b"MP3", "edge:ko-KR-InJoonNeural", ""))
        self.assertEqual(calls, {"eleven": [], "edge": ["ko-KR-InJoonNeural"]})

    def test_elevenlabs_voice_is_passed(self):
        self.write_cfg(elevenlabs_api_key="k")
        (kind, j), calls = self.tts_with("xi:nPczCjzI2devNBz1zQrb", eleven={"engine": "elevenlabs", "voice": "xi:nPczCjzI2devNBz1zQrb"})
        self.assertEqual(kind, "json")
        self.assertEqual(calls["eleven"], ["nPczCjzI2devNBz1zQrb"])

    def test_elevenlabs_voice_without_key_says_so(self):
        (kind, (data, used, note)), calls = self.tts_with("xi:nPczCjzI2devNBz1zQrb")
        self.assertEqual((kind, used), ("audio", "edge:ko-KR-SunHiNeural"))
        self.assertIn("키가 없어서", note)
        self.assertEqual(calls["eleven"], [])

    def test_elevenlabs_failure_falls_back_with_reason(self):
        self.write_cfg(elevenlabs_api_key="k")
        (kind, (data, used, note)), _ = self.tts_with("", eleven=RuntimeError("ElevenLabs 401 API 키를 확인하세요"))
        self.assertEqual(used, "edge:ko-KR-SunHiNeural")
        self.assertIn("401", note)

    def test_fallback_voice_follows_language(self):
        self.assertEqual(flight_ui.edge_default("3位は 東京から ソウル、15,860円です。"), "ja-JP-NanamiNeural")
        self.assertEqual(flight_ui.edge_default("往復 15,860円"), "ja-JP-NanamiNeural")
        self.assertEqual(flight_ui.edge_default("3위는 도쿄, 36만 원대예요."), "ko-KR-SunHiNeural")
        self.assertEqual(flight_ui.edge_default(""), "ko-KR-SunHiNeural")

    def test_all_engines_fail_is_an_error(self):
        with mock.patch.object(flight_ui, "_tts_windows", side_effect=RuntimeError("윈도우가 아니라서")):
            (kind, msg), _ = self.tts_with("edge:ko-KR-InJoonNeural", edge=b"")
        self.assertEqual(kind, "error")
        self.assertIn("윈도우가 아니라서", msg)

    def test_pexels_needs_key(self):
        with self.assertRaises(LookupError):
            flight_ui.pexels_photos("Osaka")
        with self.assertRaises(ValueError):
            flight_ui.pexels_photos("  ")

    def test_pexels_maps_photos(self):
        self.write_cfg(pexels_api_key="p-1")
        body = {"photos": [
            {"src": {"original": "https://images.pexels.com/photos/1/a.jpeg"}, "photographer": "Kim", "url": "https://www.pexels.com/photo/1/"},
            {"src": {}},  # 주소 없는 건 빼기
        ]}
        seen = []

        def fake(req, timeout=None):
            seen.append(req)
            return FakeResp(json.dumps(body).encode())

        with mock.patch("urllib.request.urlopen", fake):
            out = flight_ui.pexels_photos("Osaka <castle>")
            flight_ui.pexels_photos("Osaka <castle>")  # 캐시
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].get_header("Authorization"), "p-1")
        self.assertIn("query=Osaka+castle", seen[0].full_url)
        self.assertIn("orientation=portrait", seen[0].full_url)
        self.assertEqual(out, [{"url": "https://images.pexels.com/photos/1/a.jpeg?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1920",
                                "by": "Kim", "link": "https://www.pexels.com/photo/1/"}])


class ShortsFileTest(unittest.TestCase):
    """쇼츠 영상과 유튜브 업로드 코드는 ui/shorts.js 한 곳에만 있어야 PC 화면과 폰 대시보드가 같게 동작한다."""

    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_pc_screen_loads_shared_file_first(self):
        import re
        refs = re.findall(r'<script src="(/[^"]*)"', self.read("ui/index.html"))
        self.assertLess(refs.index("/shorts.js"), refs.index("/app.js"))  # app.js 가 window.ytMake 를 씀
        for ref in refs:
            self.assertIn(ref, flight_ui.STATIC_FILES, ref)

    def test_dashboard_loads_shared_file(self):
        self.assertIn('<script src="../ui/shorts.js"></script>', self.read("japan/index.html"))

    def test_dashboard_checks_uploaded_shorts(self):
        dash = self.read("japan/index.html")
        self.assertIn('id="yt-recent-btn"', dash)  # 올린 쇼츠 확인 (PC 자동 업로드 포함)
        self.assertIn("window.YT.recent(10, dir)", dash)  # 지금 보는 탭(한국/일본) 언어의 채널
        shared = self.read("ui/shorts.js")
        self.assertIn("const vd = verdict(w, want);", shared)  # 폰·PC 업로드 뒤 상태 확인

    def test_code_lives_in_one_place(self):
        shared = self.read("ui/shorts.js")
        self.assertIn("window.SHORTS =", shared)
        self.assertIn("window.ytMake =", shared)
        for marker in ("MediaRecorder", "youtube/v3/videos", "initTokenClient"):
            self.assertIn(marker, shared)
            for other in ("ui/app.js", "japan/index.html"):
                self.assertNotIn(marker, self.read(other), f"{marker} 가 {other} 에도 있어요")


    def test_upload_record_blocks_same_price(self):
        shared = self.read("ui/shorts.js")
        self.assertIn('legacy: "yt_uploads"', shared)  # 예전 기록도 읽어요
        self.assertIn("window.REELS = ", shared)  # 인스타그램 릴스 기록도 같은 모양으로
        self.assertIn("window.UPLOADS = ", shared)
        self.assertIn("dupe: row.top ? null : upFind(row)", shared)
        self.assertIn("upAdd(job.row, v)", shared)  # 올리고 나면 기록
        self.assertIn("그래도 유튜브에 올리기", shared)

    def test_bgm_ducks_under_narration(self):
        shared = self.read("ui/shorts.js")
        self.assertIn("function bgm(a, dest, t0, durs, speech = [], dings = [], mood = 0)", shared)
        self.assertIn("bgm(ac, dest, base, [COVER, ...durs], speech,", shared)

    def test_upload_resumes(self):
        shared = self.read("ui/shorts.js")
        self.assertIn("bytes */${job.blob.size}", shared)  # 끊기면 받은 만큼 물어보고
        self.assertIn("bytes ${from}-${size - 1}/${size}", shared)  # 나머지만 보내요
        self.assertIn("이어서 올리기", shared)

    def test_youtube_account_is_chosen_and_shown(self):
        shared = self.read("ui/shorts.js")
        self.assertIn('"select_account consent"', shared)  # 처음이거나 바꾸기를 누르면 계정·채널 고르는 창
        self.assertIn('id="yt-switch"', shared)
        self.assertIn('id="yt-switch-jp"', shared)  # 일본어 쇼츠 채널은 따로 골라요
        self.assertIn('jp: "yt_channel_jp"', shared)
        self.assertIn("youtube/v3/channels?part=snippet&mine=true", shared)  # 올리기 전에 채널 이름 보여 주기
        self.assertIn("v.snippet.channelTitle", shared)  # 올린 뒤에도 어느 채널인지
        self.assertIn("자동 업로드는 하지 않아요", shared)  # 지난번과 다른 채널이면 자동 업로드 멈춤

    def test_voice_choice_reaches_both_servers(self):
        self.assertIn("hooks.tts(t, want)", self.read("ui/shorts.js"))
        self.assertIn("voice: voice || \"\"", self.read("ui/app.js"))
        dash = self.read("japan/index.html")
        self.assertIn("JSON.stringify({ text, voice: voice || \"\" })", dash)
        self.assertIn("localTts(text, voice)", dash)
        fn = self.read("supabase/functions/tts/index.ts")
        self.assertIn("parseVoice(voice)", fn)
        self.assertIn("X-TTS-Voice", fn)

    def test_cover_photo_and_thumbnail(self):
        shared = self.read("ui/shorts.js")
        self.assertIn("if (t < COVER) return cover(c, r, I, media);", shared)  # 첫 화면은 다 보이는 표지
        self.assertIn("youtube/v3/thumbnails/set", shared)  # 업로드 뒤 표지를 썸네일로
        self.assertIn("cover: coverBlob", shared)
        self.assertIn("part=status,processingDetails", shared)
        self.assertIn("if (!I.top && midScenes(durs, I).includes(i)) dealBand(c, r, I);", shared)  # 가운데 장면 특가 띠  # 쇼츠는 처리가 끝난 뒤에 썸네일을 올려야 적용돼요
        # 썸네일은 올리자마자 한 번(폰 화면이 꺼져도 들어가 있게), 유튜브 처리가 끝난 뒤 한 번 더 넣어요
        send = shared[shared.index("async function send(tokP)"):]
        self.assertLess(send.index("early = await thumbPost("), send.index("await waitReady(tok, v.id"))
        self.assertLess(send.index("await waitReady(tok, v.id"), send.index("const t2 = await thumbPost("))


@unittest.skipUnless(shutil.which("node"), "node 가 없어서 건너뜀")
class ShortsJsTest(unittest.TestCase):
    """ui/shorts.js 를 node 에서 가짜 화면(캔버스·이미지)으로 실제로 돌려 봅니다. 네트워크는 쓰지 않아요."""

    def test_js(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "shorts_js_test.js"), str(ROOT / "ui" / "shorts.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALL OK", r.stdout)


if __name__ == "__main__":
    unittest.main()


class NoSsadaWordingTests(unittest.TestCase):
    """12/31 사용자 요청: 영상 나레이션·화면 글·제목에 '싸다'(싸요·싼·쌀까 등)는 쓰지 않고 '저렴하다'로."""

    def test_video_text_never_says_ssada(self):
        import re
        bad = []
        for i, ln in enumerate((ROOT / "ui" / "shorts.js").read_text(encoding="utf-8").splitlines(), 1):
            code = ln.split("//", 1)[0] if "//" in ln and not re.search(r"https?://", ln) else ln
            if re.search(r"(?<!비)(싸[요다게고서]|싼 |쌀까|쌀 수)", code):
                bad.append(f"{i}: {ln.strip()[:80]}")
        self.assertEqual(bad, [])
