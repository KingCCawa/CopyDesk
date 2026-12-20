"""Offline regressions for trader selection and generated notification tones."""
from io import BytesIO
import unittest
from unittest.mock import patch
import wave

from core.targets import binance_id, okx_code
from ui import sounds


class DesktopTests(unittest.TestCase):
    def test_binance_link_or_id(self):
        pid = "9990001112223334447"
        base = "https://www.binance.com/zh-CN/copy-trading/lead-details"
        for value in (pid, base + "/" + pid + "?ref=test", base + "?portfolioId=" + pid):
            self.assertEqual(binance_id(value), pid)
        for value in ("123", base + "/" + pid + "?portfolioId=12345678901",
                      base.replace("binance.com", "example.org") + "/" + pid):
            with self.assertRaises(ValueError):
                binance_id(value)

    def test_okx_link_or_code(self):
        base = "https://www.okx.com/zh-hans/copy-trading/account/"
        for code in ("aB12345678901234", "aB1234567890123456"):
            self.assertEqual(okx_code(" " + code + " "), code)
            self.assertEqual(okx_code(base + code + "?ref=test"), code)
        for url in (base + "short", base.replace("okx.com", "okx.com.example") + code,
                    base.replace("account", "news") + code):
            with self.assertRaises(ValueError):
                okx_code(url)

    @patch("api_feed.BinanceHttp")
    def test_public_directory(self, http):
        from api_feed import public_portfolios
        row = dict(leadPortfolioId="9990001112223334447", nickname="测试",
                   currentCopyCount=3, maxCopyCount=10)
        request = http.return_value.request
        response = request.return_value.__enter__.return_value
        response.json.return_value = {"code": "000000", "data": {"total": 25, "list": [row]}}
        self.assertEqual(public_portfolios(" 测试 ", 2), ([("测试", "3/10", row["leadPortfolioId"])], 25))
        query = request.call_args.kwargs["json"]
        self.assertEqual((query["nickname"], query["pageNumber"], query["pageSize"]), ("测试", 2, 20))
        response.json.return_value = {"code": "error"}
        with self.assertRaises(RuntimeError):
            public_portfolios()

    def test_distinct_wav_tones(self):
        samples = {sounds.render(name) for name in sounds.TONES}
        self.assertGreaterEqual(len(samples), 6)
        self.assertEqual(len(samples), len(sounds.TONES))
        for content in samples:
            with wave.open(BytesIO(content)) as stream:
                self.assertEqual(stream.getparams()[:3], (1, 2, 24000))
                self.assertGreater(stream.getnframes(), 2400)
                self.assertTrue(any(stream.readframes(stream.getnframes())))
