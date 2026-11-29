"""<<entity>> 알림 채널 — 계정마다 알림을 받을 곳 (채널 종류, 수신 주소). UC6 시작 조건 '알림 수신 채널이 설정되어 있다'.

지금은 디스코드 웹훅 하나다 (팀 결정 2026-11-29). 계정마다 채널 하나만 둔다 (다시 저장하면 바꾼다).
"""

from ...dm.db import connect


def find(account_id):  # 조회한다(계정) : 알림 채널
    with connect() as c:
        row = c.execute(
            "SELECT * FROM notify_channel WHERE account_id=? ORDER BY id DESC LIMIT 1", (account_id,)
        ).fetchone()
    return dict(row) if row else None


def save(account_id, kind, address):  # 저장한다(계정, 종류, 주소)
    with connect() as c:
        c.execute("DELETE FROM notify_channel WHERE account_id=?", (account_id,))
        c.execute("INSERT INTO notify_channel(account_id, kind, address) VALUES (?,?,?)", (account_id, kind, address))


def remove(account_id):  # 제거한다(계정)
    with connect() as c:
        c.execute("DELETE FROM notify_channel WHERE account_id=?", (account_id,))


def with_channel():  # 채널이 설정된 계정을 조회한다() : 계정과 채널 목록
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM notify_channel ORDER BY account_id, id")]
