#!/usr/bin/env python3
"""여러 관리자가 동시에 FAQ를 저장하고 지워도 빠지는 것이 없는지 켜져 있는 서버로 확인한다.

FAQ를 실제로 추가했다가 지우므로 시험용 사본으로 띄운 서버에만 쓴다.
서버와 같은 JWT_SECRET_KEY 환경 변수가 필요하다.

사용법:
    python scripts/check_faq_concurrent_save.py http://127.0.0.1:8080
"""

import argparse
import http.client
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.auth import JWTAuth  # noqa: E402

COUNT = 40


def call(server, method, path, admin, body=None):
    """관리자마다 다른 주소로 보낸다. 요청 수 제한이 주소별로 걸리기 때문이다."""
    conn = http.client.HTTPConnection(server, timeout=120, source_address=(f"127.0.0.{admin + 2}", 0))
    try:
        conn.request(method, path, json.dumps(body) if body else None, {
            "Authorization": f"Bearer {JWTAuth().generate_token('faq-save-check')}",
            "Content-Type": "application/json",
        })
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


def faq(server):
    status, body = call(server, "GET", "/api/admin/faq", COUNT)
    if status != 200:
        sys.exit(f"FAQ 목록을 읽지 못했습니다: {status} {body}")
    return {item["id"]: item["question"] for item in body["items"]}


def at_once(job):
    """COUNT개를 한꺼번에 시작한다."""
    barrier = threading.Barrier(COUNT)

    def run(n):
        barrier.wait()
        return job(n)

    with ThreadPoolExecutor(COUNT) as pool:
        return list(pool.map(run, range(COUNT)))


def main():
    parser = argparse.ArgumentParser(description="FAQ 동시 저장 확인")
    parser.add_argument("url", nargs="+", help="시험용 서버 주소. 여러 개면 돌아가며 보낸다")
    servers = [urlsplit(url).netloc for url in parser.parse_args().url]
    if any(not s.startswith(("127.0.0.1:", "localhost:")) for s in servers):
        sys.exit("이 컴퓨터에 띄운 시험용 서버에만 쓸 수 있습니다.")

    before = faq(servers[0])
    questions = [f"동시 저장 시험 {n}" for n in range(COUNT)]
    created = at_once(lambda n: call(servers[n % len(servers)], "POST", "/api/admin/faq", n, {
        "category": "GENERAL", "question": questions[n], "answer": "시험 답변",
    }))
    accepted = sum(status == 201 for status, _ in created)
    after = faq(servers[0])
    saved = sum(q in after.values() for q in questions)
    kept = sum(after.get(faq_id) == q for faq_id, q in before.items())
    print(f"저장: 요청 {COUNT}건, 성공 응답 {accepted}건, 파일에 남은 것 {saved}건, 기존 FAQ {kept}/{len(before)}건 유지")

    ours = [faq_id for faq_id, q in after.items() if q in questions]
    if len(ours) == COUNT:
        at_once(lambda n: call(servers[n % len(servers)], "DELETE", f"/api/admin/faq/{ours[n]}", n + COUNT))
    restored = faq(servers[0]) == before
    print(f"삭제: 시험 항목을 동시에 지운 뒤 처음 상태와 {'같음' if restored else '다름'}")
    if not (accepted == saved == COUNT and kept == len(before) and restored):
        sys.exit("실패: 사라지거나 남은 FAQ가 있습니다.")
    print("통과")


if __name__ == "__main__":
    main()
