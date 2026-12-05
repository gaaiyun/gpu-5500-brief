import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prices
from market import parse_channel, channel_template, daily_brief

CHINAMONEY = {"data": {"lastDate": "2026-10-29 9:15"}, "records": [
    {"vrtEName": "USD/CNY", "price": "6.7147"}, {"vrtEName": "EUR/CNY", "price": "7.4570"},
    {"vrtEName": "100JPY/CNY", "price": "4.2453"}, {"vrtEName": "GBP/CNY", "price": "8.9101"}]}
FRANKFURTER = {"amount": 1.0, "base": "USD", "date": "2026-10-28", "rates": {"CNY": 6.6664, "EUR": 0.89823, "GBP": 0.75258}}


def evidence():
    return {
        "sources": [{"id": "smm", "url": "https://news.smm.cn/news/104154895"},
                    {"id": "reuters", "url": "https://www.bnnbloomberg.ca/x"},
                    {"id": "trendforce", "url": "https://www.trendforce.com/x"}],
        "prices": [
            {"id": "smm_presale", "source_id": "smm", "observed_at": "2026-10-13", "value_cny": 95000, "board": "SMM 供应商预售"},
            {"id": "smm_estimate", "source_id": "smm", "observed_at": "2026-10-13", "low_cny": 90000, "high_cny": 95000},
            {"id": "theinformation_price", "source_id": "trendforce", "observed_at": "2026-10-21", "low_cny": 85000, "high_cny": 90000, "board": "The Information 售价"},
            {"id": "reuters_usd", "source_id": "reuters", "observed_at": "2026-10-20", "value_usd": 11400, "board": "路透订单价"}],
        "listings": [{"id": "fr_materiel", "label": "法国零售 PNY", "url": "https://www.comparateur-gamer.fr/prix/x",
                      "currency": "EUR", "vat_rate": 0.2, "price": 16469.95, "price_seen_at": "2026-09-30", "note": "比价站"}],
        "forecast": {"scenarios": [{"id": "base", "low": 85000, "high": 90000}]}}


def fx(usd=6.7147, day="2026-10-29"):
    return {"status": "ok", "provider": "chinamoney", "label": "人民币汇率中间价", "date": day,
            "rates": {"USD": usd, "EUR": 7.4570, "GBP": 8.9101}}


def listing(price=16469.95, since="2026-09-30"):
    return [{"id": "fr_materiel", "status": "ok", "price": price, "price_since": since}]


class FxTests(unittest.TestCase):
    def test_central_parity_parsed(self):
        rates, day = prices.parse_fx("chinamoney", CHINAMONEY)
        self.assertEqual(day, "2026-10-29")
        self.assertEqual(rates, {"USD": 6.7147, "EUR": 7.4570, "GBP": 8.9101})

    def test_usd_base_converted_to_cny_per_unit(self):
        rates, day = prices.parse_fx("frankfurter", FRANKFURTER)
        self.assertEqual(day, "2026-10-28")
        self.assertAlmostEqual(rates["EUR"], 6.6664 / 0.89823, places=4)
        self.assertAlmostEqual(rates["GBP"], 6.6664 / 0.75258, places=4)

    def test_absurd_rate_rejected(self):
        bad = {**CHINAMONEY, "records": [dict(r, price="67.147") if r["vrtEName"] == "USD/CNY" else r for r in CHINAMONEY["records"]]}
        with self.assertRaises(ValueError):
            prices.parse_fx("chinamoney", bad)

    def test_falls_back_to_next_provider(self):
        def get_json(url):
            if "chinamoney" in url:
                raise RuntimeError("blocked")
            return FRANKFURTER
        result = prices.fetch_fx(get_json, None, "2026-10-29T00:35:00+08:00")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["provider"], "frankfurter")
        self.assertIn("chinamoney", result["error"])

    def test_total_outage_keeps_last_rates(self):
        def get_json(url):
            raise RuntimeError("offline")
        result = prices.fetch_fx(get_json, fx(), "2026-10-30T00:35:00+08:00")
        self.assertEqual(result["status"], "carried")
        self.assertEqual(result["rates"]["USD"], 6.7147)
        self.assertEqual(result["date"], "2026-10-29")


class ListingTests(unittest.TestCase):
    def page(self, block):
        return f'<html><head><script type="application/ld+json">{block}</script></head><body>£7.95</body></html>'

    def test_aggregate_offer_low_price(self):
        html = self.page('{"@type":"Product","offers":{"@type":"AggregateOffer","lowPrice":"16469.95","priceCurrency":"EUR"}}')
        self.assertEqual(prices.parse_listing(html, "EUR"), 16469.95)

    def test_offer_inside_graph(self):
        html = self.page('{"@graph":[{"@type":"Product","offers":[{"@type":"Offer","price":"12810","priceCurrency":"GBP"}]}]}')
        self.assertEqual(prices.parse_listing(html, "GBP"), 12810)

    def test_other_currency_rejected(self):
        html = self.page('{"@type":"Product","offers":{"@type":"Offer","price":"12810","priceCurrency":"USD"}}')
        with self.assertRaises(ValueError):
            prices.parse_listing(html, "GBP")

    def test_stock_wording_comes_from_the_page_text(self):
        html = '<div>Buy now <a href="#x">In stock in over 15 days</a> Be notified</div><script>In stock today</script>'
        self.assertEqual(prices.parse_stock(html, r"In stock in over \d+ days|Out of stock|In stock"), "In stock in over 15 days")
        html = "<p>Availability: Pre order now for stock allocation - Only UK</p>"
        self.assertEqual(prices.parse_stock(html, r"Availability:\s*([^-]{3,60}?)\s*-"), "Pre order now for stock allocation")
        self.assertIsNone(prices.parse_stock("<p>nothing</p>", r"In stock"))

    def test_changed_stock_wording_is_recorded_and_a_missing_one_keeps_the_last(self):
        page = lambda stock: self.page('{"@type":"Product","offers":{"@type":"AggregateOffer","lowPrice":"16469.95","priceCurrency":"EUR"}}') + stock
        seed = dict(evidence()["listings"][0], stock_pattern=r"In stock in over \d+ days|In stock")
        first = prices.check_listing(seed, listing()[0], lambda _: page("In stock in over 15 days"), "2026-10-30T00:35:00+08:00")
        self.assertEqual((first["stock"], first["stock_since"]), ("In stock in over 15 days", "2026-10-30"))
        later = prices.check_listing(seed, first, lambda _: page("In stock"), "2026-11-02T00:35:00+08:00")
        self.assertEqual((later["stock"], later["stock_since"]), ("In stock", "2026-11-02"))
        gone = prices.check_listing(seed, later, lambda _: page(""), "2026-11-03T00:35:00+08:00")
        self.assertEqual((gone["stock"], gone["stock_since"]), ("In stock", "2026-11-02"))

    def test_unchanged_price_keeps_its_date(self):
        html = self.page('{"@type":"Product","offers":{"@type":"AggregateOffer","lowPrice":"16469.95","priceCurrency":"EUR"}}')
        seed = evidence()["listings"][0]
        result = prices.check_listing(seed, listing()[0], lambda _: html, "2026-10-30T00:35:00+08:00")
        self.assertEqual(result["price_since"], "2026-09-30")

    def test_new_price_dated_today(self):
        html = self.page('{"@type":"Product","offers":{"@type":"AggregateOffer","lowPrice":"15999.00","priceCurrency":"EUR"}}')
        seed = evidence()["listings"][0]
        result = prices.check_listing(seed, listing()[0], lambda _: html, "2026-10-30T00:35:00+08:00")
        self.assertEqual((result["price"], result["price_since"], result["previous_price"]), (15999.0, "2026-10-30", 16469.95))

    def test_implausible_price_keeps_previous(self):
        html = self.page('{"@type":"Product","offers":{"@type":"Offer","price":"129.99","priceCurrency":"EUR"}}')
        seed = evidence()["listings"][0]
        result = prices.check_listing(seed, listing()[0], lambda _: html, "2026-10-30T00:35:00+08:00")
        self.assertEqual((result["status"], result["price"]), ("failed", 16469.95))


class BoardTests(unittest.TestCase):
    def board(self, previous=None, rates=None, rows=None, feed=None):
        return prices.build_board(evidence(), None, rates or fx(), rows or listing(), feed or [], date(2026, 10, 29), previous)

    def test_dollar_order_price_converted_with_and_without_vat(self):
        row = next(r for r in self.board()["rows"] if r["id"] == "reuters_usd")
        self.assertEqual((row["cny"], row["cny_vat"]), (76548, 86499))
        self.assertTrue(row["converted"])

    def test_eu_retail_drops_local_vat_before_conversion(self):
        row = next(r for r in self.board()["rows"] if r["id"] == "fr_materiel")
        self.assertEqual(row["cny"], round(16469.95 / 1.2 * 7.4570))

    def test_b2b_net_price_converted_without_removing_vat(self):
        ev = evidence()
        ev["listings"].append({"id": "de_b2b", "label": "德国 B2B", "url": "https://industry-electronics.com/x", "currency": "EUR",
                               "vat_rate": 0.19, "ex_vat": True, "price": 13894.0, "price_seen_at": "2026-10-30", "note": "B2B"})
        board = prices.build_board(ev, None, fx(), listing() + [{"id": "de_b2b", "status": "ok", "price": 13894.0,
                                                                  "price_since": "2026-10-30"}], [], date(2026, 10, 30), None)
        row = next(r for r in board["rows"] if r["id"] == "de_b2b")
        self.assertEqual(row["cny"], round(13894.0 * 7.4570))
        self.assertIn("不含增值税", row["native"])

    def test_domestic_range_ignores_converted_prices(self):
        domestic = self.board()["domestic"]
        self.assertEqual((domestic["low"], domestic["high"], domestic["count"]), (85000, 95000, 2))
        self.assertEqual(domestic["latest_date"], "2026-10-21")

    def test_rate_move_is_not_a_new_quote(self):
        board = self.board(previous=self.board(rates=fx(6.7165, "2026-10-28")))
        kinds = {c["id"]: c["kind"] for c in board["changes"]}
        self.assertEqual(kinds["reuters_usd"], "汇率")
        self.assertTrue(board["summary"].startswith("今日无新报价"))
        self.assertIn("2026-10-21", board["summary"])

    def test_stock_change_is_reported_once_there_is_an_earlier_reading(self):
        day = date(2026, 10, 29)
        old = prices.build_board(evidence(), None, fx(), [dict(listing()[0], stock="In stock in over 15 days")], [], day, None)
        new = prices.build_board(evidence(), None, fx(), [dict(listing()[0], stock="In stock")], [], day, old)
        change = next(c for c in new["changes"] if c["kind"] == "货况")
        self.assertIn("In stock in over 15 days → In stock", change["text"])
        self.assertIn("货况", new["summary"])
        first = prices.build_board(evidence(), None, fx(), listing(), [], day, None)
        again = prices.build_board(evidence(), None, fx(), [dict(listing()[0], stock="In stock")], [], day, first)
        self.assertFalse([c for c in again["changes"] if c["kind"] == "货况"])

    def test_old_quote_added_today_is_backfill_not_a_new_quote(self):
        ev = evidence()
        ev["sources"].append({"id": "lp", "url": "https://example.com/lp"})
        ev["prices"].append({"id": "lp_price", "source_id": "lp", "observed_at": "2026-10-09", "value_cny": 89999, "board": "旧预售页"})
        yesterday = prices.build_board(evidence(), None, fx(), listing(), [], date(2026, 10, 29), None)
        board = prices.build_board(ev, None, fx(), listing(), [], date(2026, 10, 29), yesterday)
        change = next(c for c in board["changes"] if c["id"] == "lp_price")
        self.assertEqual(change["kind"], "补录")
        self.assertIn("2026-10-09", change["text"])
        self.assertIn("补录", board["summary"])
        self.assertIn("今日无新报价", board["summary"])

    def test_every_dollar_report_marks_its_day_on_the_trend(self):
        ev = evidence()
        ev["sources"].append({"id": "bb", "url": "https://example.com/bb"})
        ev["prices"].append({"id": "bb_usd", "source_id": "bb", "observed_at": "2026-10-29", "value_usd": 11000, "board": "彭博单价下限"})
        series = prices.build_series(ev, None, prices.parse_fx_history(CCPR_HISTORY), [], [], date(2026, 10, 29))
        self.assertIn("彭博单价下限", series[-1]["events"])

    def test_dollar_floor_keeps_its_wording(self):
        ev = evidence()
        ev["sources"].append({"id": "bb", "url": "https://example.com/bb"})
        ev["prices"].append({"id": "bb_usd", "source_id": "bb", "observed_at": "2026-10-29", "value_usd": 11000, "native": "超过 $11,000", "board": "彭博单价下限", "board_note": "匿名信源，是下限"})
        row = next(r for r in prices.build_board(ev, None, fx(), listing(), [], date(2026, 10, 29), None)["rows"] if r["id"] == "bb_usd")
        self.assertEqual(row["native"], "超过 $11,000")
        self.assertEqual(row["note"], "匿名信源，是下限")
        self.assertTrue(row["converted"])

    def test_new_listing_price_is_reported(self):
        board = self.board(previous=self.board(), rows=listing(15999.0, "2026-10-29"))
        change = next(c for c in board["changes"] if c["id"] == "fr_materiel")
        self.assertEqual(change["kind"], "新报价")
        self.assertIn("新报价", board["summary"])

    def test_only_checked_feed_prices_enter(self):
        feed = [{"id": "a", "grade": "B", "price_cny": [92000, 92000], "published_at": "2026-10-28", "publisher": "雷峰网",
                 "url": "https://www.leiphone.com/a", "title": "渠道报价", "age_days": 1},
                {"id": "b", "grade": "C", "price_cny": [70000, 70000], "published_at": "2026-10-28", "publisher": "某公众号",
                 "url": "https://mp.weixin.qq.com/s/b", "title": "传闻", "age_days": 1}]
        ids = [r["id"] for r in self.board(feed=feed)["rows"]]
        self.assertIn("feed:a", ids)
        self.assertNotIn("feed:b", ids)

    def test_feed_price_promoted_to_evidence_is_not_counted_twice(self):
        smm = next(s["url"] for s in evidence()["sources"] if s["id"] == "smm")
        feed = [{"id": "w", "grade": "B", "price_cny": [95000, 95000], "published_at": "2026-10-28", "publisher": "SMM",
                 "url": smm, "title": "预售", "age_days": 1}]
        ids = [r["id"] for r in self.board(feed=feed)["rows"]]
        self.assertIn("smm_presale", ids)
        self.assertNotIn("feed:w", ids)

    def test_no_rates_leaves_foreign_prices_unconverted(self):
        board = self.board(rates={"status": "failed", "rates": None, "error": "offline"})
        row = next(r for r in board["rows"] if r["id"] == "reuters_usd")
        self.assertIsNone(row["cny"])
        self.assertIn("汇率", board["summary"])


CCPR_HISTORY = {"data": {"head": ["USD/CNY", "EUR/CNY", "GBP/CNY"]}, "records": [
    {"date": "2026-10-29", "values": ["6.7147", "7.4570", "8.9101"]},
    {"date": "2026-10-28", "values": ["6.7165", "7.4499", "8.9097"]},
    {"date": "2026-10-20", "values": ["6.6780", "7.4900", "8.9000"]}]}


class SeriesTests(unittest.TestCase):
    def test_parity_history_parsed(self):
        rates = prices.parse_fx_history(CCPR_HISTORY)
        self.assertEqual(rates["2026-10-28"], {"USD": 6.7165, "EUR": 7.4499, "GBP": 8.9097})

    def test_history_merge_keeps_old_days_and_trims_window(self):
        merged = prices.merge_fx_history({"2026-01-01": {"USD": 7.0}, "2026-10-01": {"USD": 6.7}},
                                         prices.parse_fx_history(CCPR_HISTORY), date(2026, 10, 29))
        self.assertNotIn("2026-01-01", merged)
        self.assertEqual(sorted(merged)[0], "2026-10-01")
        self.assertEqual(merged["2026-10-29"]["USD"], 6.7147)

    def test_series_uses_only_what_was_known_that_day(self):
        series = prices.build_series(evidence(), None, prices.parse_fx_history(CCPR_HISTORY), [], [], date(2026, 10, 29))
        by_day = {p["date"]: p for p in series}
        self.assertEqual((by_day["2026-10-13"]["low"], by_day["2026-10-13"]["high"]), (95000, 95000))
        self.assertEqual((by_day["2026-10-21"]["low"], by_day["2026-10-21"]["high"]), (85000, 95000))
        self.assertIsNone(by_day["2026-10-19"]["usd_vat"])
        # Weekend and holiday gaps carry the last published parity.
        self.assertEqual(by_day["2026-10-24"]["usd_vat"], round(11400 * 6.6780 * 1.13))
        self.assertEqual(by_day["2026-10-29"]["usd_vat"], 86499)
        self.assertEqual(by_day["2026-10-21"]["events"], ["The Information 售价"])


class QuoteTests(unittest.TestCase):
    TEXT = ("# 团队询价\n日期,单价,含税,交期,数量,来源类型,备注\n"
            "2026-10-29,92000,含税,现货,10,供应商报价,深圳\n"
            "2026-10-29,9200,含税,现货,10,供应商报价,单位写错\n"
            "2026-11-30,92000,含税,现货,10,供应商报价,未来日期\n"
            "2026-10-28,93000,不含税,两周,,同行群,\n")

    def test_valid_rows_kept_bad_rows_reported(self):
        rows, rejected = prices.load_quotes(self.TEXT, date(2026, 10, 29))
        self.assertEqual([r["price"] for r in rows], [92000, 93000])
        self.assertEqual(len(rejected), 2)

    def test_team_quotes_listed_but_kept_out_of_published_range(self):
        rows, _ = prices.load_quotes(self.TEXT, date(2026, 10, 29))
        board = prices.build_board(evidence(), None, fx(), listing(), [], date(2026, 10, 29), None, quotes=rows)
        team = [r for r in board["rows"] if r["kind"] == "团队询价"]
        self.assertEqual(len(team), 2)
        self.assertIn("未公开核实", team[0]["note"])
        self.assertEqual(board["domestic"]["high"], 95000)
        self.assertEqual(board["domestic"]["low"], 85000)


ISSUE_BODY = ("### 单价（元/张）\n\n98,000\n\n### 来源\n\n闲鱼\n\n### 含税\n\n未知\n\n### 交期或货况\n\n现货\n\n"
              "### 数量\n\n_No response_\n\n### 看到的日期\n\n2026-10-29\n\n### 链接\n\nhttps://www.goofish.com/item?id=123\n\n"
              "### 凭证（截图或原文）\n\n![image](https://github.com/user-attachments/assets/abc)\n\n### 备注\n\n卖家称深圳自提")


def issue(**kw):
    base = {"number": 7, "html_url": "https://github.com/gaaiyun/gpu-5500-brief/issues/7", "author_association": "OWNER",
            "created_at": "2026-10-29T03:00:00Z", "body": ISSUE_BODY, "labels": [{"name": "报价"}]}
    base.update(kw)
    return base


class IssueQuoteTests(unittest.TestCase):
    def test_form_becomes_quote_with_link_and_evidence(self):
        rows, rejected = prices.quotes_from_issues([issue()], date(2026, 10, 29))
        self.assertEqual(rejected, [])
        row = rows[0]
        self.assertEqual((row["price"], row["source"], row["date"], row["tax"]), (98000, "闲鱼", "2026-10-29", "未知"))
        self.assertEqual(row["url"], "https://www.goofish.com/item?id=123")
        self.assertTrue(row["evidence"])

    def test_outsiders_ignored(self):
        rows, rejected = prices.quotes_from_issues([issue(author_association="NONE")], date(2026, 10, 29))
        self.assertEqual(rows, [])

    def test_bad_price_reported(self):
        rows, rejected = prices.quotes_from_issues([issue(body=ISSUE_BODY.replace("98,000", "9.8"))], date(2026, 10, 29))
        self.assertEqual(rows, [])
        self.assertIn("#7", rejected[0]["line"])

    def test_blank_date_uses_submission_day(self):
        body = ISSUE_BODY.replace("2026-10-29", "_No response_")
        rows, _ = prices.quotes_from_issues([issue(body=body, created_at="2026-10-28T17:00:00Z")], date(2026, 10, 29))
        self.assertEqual(rows[0]["date"], "2026-10-29")

    def test_online_listing_row_links_to_listing(self):
        rows, _ = prices.quotes_from_issues([issue()], date(2026, 10, 29))
        board = prices.build_board(evidence(), None, fx(), listing(), [], date(2026, 10, 29), None, quotes=rows)
        row = next(r for r in board["rows"] if r["id"] == "issue:7")
        self.assertEqual(row["kind"], "网上挂价")
        self.assertEqual(row["url"], "https://www.goofish.com/item?id=123")
        self.assertIn("有截图", row["note"])


def channel_payload(start_day):
    rows = []
    for i in range(14):
        mid = 90000 + (i * 37) % 300
        rows.append({"dateStr": date(2026, 10, start_day + i).isoformat(), "avgPrice": mid, "avgSupplyPrice": round(mid * 1.015),
                     "avgDemandPrice": round(mid * .985), "high": 93000, "low": 85000, "volume": (5 + i * 32) % 45 + 5})
    return {"success": True, "data": [{"name": "NVIDIA RTX PRO 5500 84GB", "model": "RTX PRO 5500", "currentMinSupply": "86000.00",
                                       "currentMaxDemand": "88728.00", "spec_attributes": {"最新报价日期": "2026-09-22", "期货交期": "3个月（约90天）", "货况说明": "3个月期货 / 预订"},
                                       "chartData": rows}]}


class TemplateTests(unittest.TestCase):
    def test_redated_series_detected(self):
        yesterday = parse_channel(channel_payload(12), "2026-10-25T20:00:00+08:00")
        today = parse_channel(channel_payload(13), "2026-10-26T20:00:00+08:00")
        self.assertTrue(channel_template(today, yesterday)["redated"])

    def test_changed_series_not_redated(self):
        yesterday = parse_channel(channel_payload(12), "2026-10-25T20:00:00+08:00")
        moved = channel_payload(13)
        moved["data"][0]["chartData"][-1]["avgPrice"] = 91000
        today = parse_channel(moved, "2026-10-26T20:00:00+08:00")
        self.assertFalse(channel_template(today, yesterday)["redated"])

    def test_brief_drops_fake_daily_change(self):
        yesterday = parse_channel(channel_payload(12), "2026-10-25T20:00:00+08:00")
        today = parse_channel(channel_payload(13), "2026-10-26T20:00:00+08:00")
        today["template"] = channel_template(today, yesterday)
        board = prices.build_board(evidence(), today, fx(), listing(), [], date(2026, 10, 26), None)
        brief = daily_brief(evidence(), today, yesterday, board)
        text = " ".join(x["text"] for x in brief["items"])
        self.assertNotIn("较上日", text)
        self.assertIn("不计入涨跌", text)
        self.assertEqual([c["field"] for c in brief["channel_changes"]], [])


if __name__ == "__main__":
    unittest.main()
