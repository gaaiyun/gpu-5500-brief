"""Tell the owner when the daily run fails before the site is republished.

The message goes to the PushPlus token holder only (no group topic). It is sent on the first failure after a good run,
so a pipeline that stays broken sends one message rather than one per patrol. From 11-27 to 12-05 a failing test kept
the site on 11-27 data for nine days and nobody was told."""
import os
import sys

import requests

API = "https://api.github.com"
PUSHPLUS = "https://www.pushplus.plus/send"


def previous_conclusion(runs, run_id):
    """Conclusion of the newest finished run other than this one; cancelled and skipped runs do not count."""
    for run in runs:
        if str(run.get("id")) != str(run_id) and run.get("conclusion") in ("success", "failure"):
            return run["conclusion"]
    return None


def should_alert(previous):
    return previous != "failure"


def message(repo, run_id, server="https://github.com"):
    url = f"{server}/{repo}/actions/runs/{run_id}"
    return ("5500 行情站本轮运行失败，网站、镜像和晨报都停在上一次成功的数据，群里不会收到旧日报。"
            f"<br>运行记录：<a href=\"{url}\">{url}</a><br>连续失败只提醒这一次。")


def main():
    token, gh_token = os.getenv("PUSHPLUS_TOKEN", "").strip(), os.getenv("GITHUB_TOKEN", "").strip()
    repo, run_id = os.getenv("GITHUB_REPOSITORY", ""), os.getenv("GITHUB_RUN_ID", "")
    if not (token and gh_token and repo and run_id):
        print("缺少推送凭据或运行信息，跳过失败提醒")
        return 0
    response = requests.get(f"{API}/repos/{repo}/actions/workflows/daily.yml/runs",
                            params={"status": "completed", "per_page": 10},
                            headers={"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json"},
                            timeout=20)
    response.raise_for_status()
    previous = previous_conclusion(response.json().get("workflow_runs", []), run_id)
    if not should_alert(previous):
        print("上一轮也失败，已经提醒过，本轮不再提醒")
        return 0
    body = {"token": token, "title": "5500 行情站运行失败", "template": "html",
            "content": message(repo, run_id, os.getenv("GITHUB_SERVER_URL", "https://github.com"))}
    result = requests.post(PUSHPLUS, json=body, timeout=20)
    data = result.json() if result.headers.get("content-type", "").startswith("application/json") else {}
    if result.status_code != 200 or data.get("code") != 200:
        print(f"失败提醒没有送达：HTTP {result.status_code} code={data.get('code')}", file=sys.stderr)
        return 1
    print("已提醒站长：本轮运行失败")
    return 0


if __name__ == "__main__":
    sys.exit(main())
