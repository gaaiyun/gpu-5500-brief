import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from market import parse_channel, daily_brief, channel_template, channel_record


def payload():
    rows=[]
    for i in range(14):
        mid=90000+i*10
        rows.append({"dateStr":f"2026-10-{12+i}","avgPrice":mid,"avgSupplyPrice":round(mid*1.015),"avgDemandPrice":round(mid*.985),"high":93000,"low":85000,"volume":(5+i*32)%45+5})
    return {"success":True,"data":[{"name":"NVIDIA RTX PRO 5500 84GB","model":"RTX PRO 5500","unit":"张","currentMinSupply":"86000.00","currentMaxDemand":"88728.00","spec_attributes":{"最新报价日期":"2026-09-22","期货交期":"3个月（约90天）","货况说明":"3个月期货 / 预订"},"chartData":rows}]}


class MarketTests(unittest.TestCase):
    def test_exact_model_not_monitor(self):
        p=payload();p["data"].append({"name":"飞利浦 27E2N5500 显示器"})
        result=parse_channel(p,"2026-10-25T20:00:00+08:00")
        self.assertEqual(result["model"],"RTX PRO 5500")

    def test_independence_not_assumed(self):
        result=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
        self.assertFalse(result["independent_market_samples"])
        self.assertEqual(result["stats"]["fixed_offset_points"],14)

    def test_original_quote_date_retained(self):
        result=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
        self.assertEqual(result["quote_date"],"2026-09-22")
        self.assertEqual(result["latest"]["date"],"2026-10-25")

    def test_future_rejected(self):
        with self.assertRaises(ValueError):parse_channel(payload(),"2026-10-24T20:00:00+08:00")

    def test_nan_rejected(self):
        p=payload();p["data"][0]["chartData"][0]["avgPrice"]=float('nan')
        with self.assertRaises(ValueError):parse_channel(p,"2026-10-25T20:00:00+08:00")

    def test_duplicate_dates_rejected(self):
        p=payload();p["data"][0]["chartData"][1]["dateStr"]="2026-10-12"
        with self.assertRaises(ValueError):parse_channel(p,"2026-10-25T20:00:00+08:00")

    def test_daily_change_is_separate_from_verified_price(self):
        market=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
        previous={"latest":dict(market["latest"],ask=90000)}
        result=daily_brief({"forecast":{"scenarios":[{"id":"base","low":85000,"high":90000}]}},market,previous)
        self.assertEqual(result["channel_changes"][0]["field"],"ask")
        self.assertNotIn("verified_price",result)

    def test_formula_curve_reports_only_real_quote_changes(self):
        market=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
        market["template"]=channel_template(market,None)
        self.assertTrue(market["template"]["formula"])
        previous=dict(market,min_ask=88000,latest=dict(market["latest"],ask=90000))
        result=daily_brief({"forecast":{"scenarios":[{"id":"base","low":85000,"high":90000}]}},market,previous)
        self.assertEqual([c["field"] for c in result["channel_changes"]],["min_ask"])

    def test_no_bid_and_unrecorded_curve_are_read_not_rejected(self):
        # The API from 11-24: highest bid "--", a flat curve the platform marks isRecorded false.
        p=payload();item=p["data"][0];item["currentMaxDemand"]="--"
        item["chartData"]=[dict(r,avgPrice=86000,avgSupplyPrice=86000,avgDemandPrice=86000,high=86000,low=86000,volume=0,isRecorded=False) for r in item["chartData"]]
        market=parse_channel(p,"2026-10-25T20:00:00+08:00")
        self.assertIsNone(market["max_bid"])
        self.assertEqual(market["min_ask"],86000)
        template=channel_template(market,None)
        self.assertTrue(template["synthetic"])
        self.assertTrue(template["unrecorded"])
        self.assertIn("未记录",template["reasons"][-1])

    def test_bid_above_ask_is_kept(self):
        p=payload();last=p["data"][0]["chartData"][-1]
        last.update(avgSupplyPrice=68000,avgDemandPrice=71400,high=71400,low=68000)
        market=parse_channel(p,"2026-10-25T20:00:00+08:00")
        self.assertEqual((market["latest"]["ask"],market["latest"]["bid"]),(68000,71400))
        p["data"][0]["chartData"][0].update(high=1,low=2)
        with self.assertRaises(ValueError):parse_channel(p,"2026-10-25T20:00:00+08:00")

    def test_supply_brief_counts_down_to_the_next_delivery(self):
        from datetime import date
        market=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
        evidence={"forecast":{"scenarios":[{"id":"base","low":85000,"high":90000}],"version":"2026-11-04-v3","issued_at":"2026-11-04","thesis":"基准不变"},
                  "supply":{"source":"彭博","as_of":"2026-11-04","summary":"未来 4 个月只到约 1%","confirmed":"目前只有前两批获确认",
                            "milestones":[{"date":"2026-12-31","label":"首批数千颗","when":"年底前"},{"date":"2027-02-28","label":"第二批数万颗","when":"约 2027 年 2 月"}]}}
        items={i["title"]:i["text"] for i in daily_brief(evidence,market,None,today=date(2026,11,4))["items"]}
        self.assertIn("首批数千颗年底前（还有 57 天）",items["供应与交付"])
        self.assertIn("第二批数万颗约 2027 年 2 月",items["供应与交付"])
        self.assertIn("基准不变",items["当前预测"])
        later={i["title"]:i["text"] for i in daily_brief(evidence,market,None,today=date(2027,1,5))["items"]}
        self.assertIn("首批数千颗年底前（节点已过，待核实到货）",later["供应与交付"])
        self.assertIn("第二批数万颗约 2027 年 2 月（还有 54 天）",later["供应与交付"])

    def test_record_keeps_each_date_as_first_published(self):
        # The platform republishes its 14 points under shifted dates; the page's long curve keeps what it showed first.
        point=lambda d,v:{"date":d,"mid":v,"ask":v,"bid":v,"high":v,"low":v,"activity":0}
        states=[{"date":"2026-10-26","channel":{"series":[point("2026-10-25",95),point("2026-10-26",96)]}},
                {"date":"2026-10-25","channel":{"series":[point("2026-10-24",90),point("2026-10-25",91)]}},
                {"date":"2026-10-27","channel":None}]
        record=channel_record(states)
        self.assertEqual([(r["date"],r["mid"],r["collected"]) for r in record],
                         [("2026-10-24",90,"2026-10-25"),("2026-10-25",91,"2026-10-25"),("2026-10-26",96,"2026-10-26")])

    def test_rate_limited_headline_feed_is_retried(self):
        # 12-05: four Google News queries leave at once and the fourth gets 429.
        import requests, update
        calls, waits = [], []
        def fetch(url):
            calls.append(url)
            if len(calls) == 1:
                response = requests.Response(); response.status_code = 429
                raise requests.HTTPError("429 Client Error: Too Many Requests", response=response)
            return b"<rss><channel></channel></rss>", url, "application/rss+xml"
        old = update.fetch; update.fetch = fetch
        try:
            result = update.collect_feed(("major", '"RTX PRO 5500"'), "2026-12-05T17:31:24+08:00", pause=waits.append)
        finally:
            update.fetch = old
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(waits), 1)

    def test_failure_keeps_original_collection_time(self):
        import update
        old=update.fetch
        update.fetch=lambda _: (_ for _ in ()).throw(RuntimeError('offline'))
        try:
            market=parse_channel(payload(),"2026-10-25T20:00:00+08:00")
            result=update.check_source({"id":"qudao","url":"https://qudao.co/api/trends?timeframe=daily","published_at":None},{"market":market,"last_success_at":"2026-10-25T20:00:00+08:00"},"2026-10-26T00:35:00+08:00")
            self.assertEqual(result["status"],"failed")
            self.assertEqual(result["market"]["collected_at"],"2026-10-25T20:00:00+08:00")
        finally:update.fetch=old


if __name__ == '__main__':unittest.main()
