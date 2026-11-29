"""<<entity>> 알림 발송 기록 — 계정·공지마다 발송 시각, 결과(성공/실패), 재시도 횟수 (UC6 정상 7, 예외 2)."""

from ...dm.db import connect, now_text

SENT, FAILED = "성공", "실패"


def record(account_id, notice_id, result, retry=0):  # 기록한다(계정, 공지, 발송 시각, 결과)
    with connect() as c:
        c.execute(
            "INSERT INTO notify_log(account_id, notice_id, sent_at, result, retry) VALUES (?,?,?,?,?)",
            (account_id, notice_id, now_text(), result, retry),
        )


def record_failure(account_id, notice_id, retry):  # 실패를 기록한다(계정, 공지, 재시도 횟수)
    record(account_id, notice_id, FAILED, retry)


def sent_ids(account_id):  # 이미 보낸 공지를 조회한다(계정) : 보낸 공지 (같은 공지를 두 번 보내지 않는다)
    with connect() as c:
        rows = c.execute(
            "SELECT DISTINCT notice_id FROM notify_log WHERE account_id=? AND result=?", (account_id, SENT)
        )
        return {r["notice_id"] for r in rows}


def recent(account_id=None, limit=10):  # 조회한다(계정) : 최근 발송 기록 (계정 없이 부르면 시연 패널용 전체)
    q = (
        "SELECT l.*, n.title FROM notify_log l LEFT JOIN notice n ON n.id=l.notice_id "
        + ("WHERE l.account_id=? " if account_id else "")
        + "ORDER BY l.id DESC LIMIT ?"
    )
    args = (account_id, limit) if account_id else (limit,)
    with connect() as c:
        return [dict(r) for r in c.execute(q, args)]
