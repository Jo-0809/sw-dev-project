"""<<control>> 알림 제어 — 지원 가능하지만 아직 열지 않은 공고 중 마감 임박(3일 이내)을 골라 알림 채널로 보낸다 (UC6).

정상   1 발송 시각이 되면(알림 스케줄러) 시작 → 2 계정마다 지원 가능 공지 조회(판정 엔진)
       → 3 마감 3일 이내이면서 열지 않은 공지 선별(열람 기록) → 4 메시지 생성
       → 5 채널로 발송 요청(알림 발송 연결) → 6 발송 결과 응답 → 7 결과와 발송 시각 기록(알림 발송 기록)
대안 1 선별된 공지가 없으면 그 계정에는 보내지 않는다
대안 2 여러 건이면 마감 가까운 순으로 묶어 메시지 하나로 만든다
예외 1 발송이 실패하면 최대 3회까지 재발송한다 (1초, 2초, 4초 뒤. 디스코드가 기다리라고 하면 그만큼)
예외 2 재발송도 모두 실패하면 실패를 기록하고, 다음 발송 주기에 다시 시도한다 (성공 기록이 없어 다시 골라진다)

구현하면서 정한 것 (명세에 없는 것)
- 한 번 보낸 공지는 그 계정에 다시 보내지 않는다. 발송 주기(30분)마다 돌아서, 안 그러면 같은 공고를 계속 보낸다.
- 마감 시각이 지난 공지는 보내지 않는다 (품질 시나리오 #3 '마감 후 발송 0건').
- 채널 저장·테스트 발송도 알림 제어가 맡는다 (알림 설정 화면 → 알림 제어 → 알림 채널 / 알림 발송 연결).
"""

import threading
import time

from ... import config
from ..external import notifier
from ..notice import engine, notice, view_log
from ..user import channel, profile
from . import send_log

POSSIBLE = "지원 가능"
WEEK = "월화수목금토일"


def _dday_text(dday):
    return "D-day" if dday == 0 else f"D-{dday}"


def _deadline_text(due):
    return f"{due.month:02d}-{due.day:02d}({WEEK[due.weekday()]}) {due:%H:%M}"


class NotifyCtl:
    max_retry = config.NOTIFY_MAX_RETRY  # -최대 재시도 횟수 = 3

    def __init__(self):
        self._lock = threading.Lock()
        self.last_run = {"at": None, "result": []}

    def is_running(self):  # 설계 외: 시연 패널 표시용
        return self._lock.locked()

    # ---- UC6 정상 흐름 ----
    def start(self):  # 알림 발송을 시작한다()
        if not self._lock.acquire(blocking=False):  # 스케줄러와 '지금 알림'이 겹치면 하나만
            return None
        try:
            results = [self._notify_account(ch) for ch in channel.with_channel()]  # 채널이 설정된 계정을 조회한다()
            self.last_run = {"at": config.now().strftime("%Y-%m-%d %H:%M:%S"), "result": results}
            return self.last_run
        finally:
            self._lock.release()

    def _notify_account(self, ch):
        aid = ch["account_id"]
        res = {"account_id": aid, "selected": [], "ok": None, "retry": 0, "error": None, "note": ""}
        prof = profile.find(aid)  # 조회한다(계정) : 프로필
        if prof is None:
            res["note"] = "프로필이 없어 판정할 수 없음"
            return res
        judged = engine.judge(prof)  # 판정한다(프로필) : 판정 목록
        selected = self._unviewed(aid, self._imminent(judged))
        if not selected:  # 대안 1
            res["note"] = "보낼 공고 없음"
            return self._skip(res)
        message, included = self._message(selected)
        ok, retry, error = self._send(ch, message)
        for item in included:
            nid = item["notice"]["id"]
            if ok:
                send_log.record(aid, nid, send_log.SENT, retry)  # 기록한다(계정, 공지, 발송 시각, 결과)
            else:
                send_log.record_failure(aid, nid, retry)  # 실패를 기록한다(계정, 공지, 재시도 횟수) (예외 2)
        res.update(selected=[i["notice"]["title"] for i in included], ok=ok, retry=retry, error=error)
        return res

    def _skip(self, res):  # 이 계정은 건너뛴다()
        return res

    def _imminent(self, judged):  # 지원 가능 중 마감 3일 이내 공지를 고른다(판정 목록) : 임박
        now, today = config.now(), config.today()
        out = []
        for nid, j in judged.items():
            if j["verdict"] != POSSIBLE:
                continue
            n = notice.get(nid)  # 조회한다(번호) : 공지
            due = notice.deadline_at(n["deadline"]) if n else None
            if due is None or due <= now:  # 마감일 모름 · 이미 마감 → 보내지 않음
                continue
            dday = (due.date() - today).days
            if dday <= config.NOTIFY_DAYS:
                out.append({"notice": n, "dday": dday, "due": due})
        return sorted(out, key=lambda i: i["due"])

    def _unviewed(self, account_id, imminent):  # 열람하지 않은 공지만 남긴다(임박, 열람) : 선별
        ids = [i["notice"]["id"] for i in imminent]
        seen = view_log.viewed(account_id, ids)  # 열람 여부를 조회한다(계정, 임박) : 열람 여부
        sent = send_log.sent_ids(account_id)  # 이미 보낸 공지 (구현에서 정한 것)
        return [i for i in imminent if i["notice"]["id"] not in seen and i["notice"]["id"] not in sent]

    def _message(self, selected):  # 메시지를 생성한다(선별)
        """마감 가까운 순으로 묶은 메시지 하나 (대안 2). 디스코드 2000자를 넘으면 들어가는 데까지만 넣고,
        남은 공고는 보내지 않은 것으로 두어 다음 주기에 보낸다. (메시지, 넣은 공고 목록)"""
        head = f"**[놓칠뻔] 마감 임박 공고 {{n}}건**\n아직 열지 않은 지원 가능 공고 중 마감 {config.NOTIFY_DAYS}일 이내예요.\n"
        lines, included = [], []
        for i in selected:
            n = i["notice"]
            block = (
                f"\n**{_dday_text(i['dday'])}** {n['title']}\n"
                f"{n['source_name']} · 마감 {_deadline_text(i['due'])}\n"
                f"이 공고 확인하기: <{config.SELF_URL.rstrip('/')}/notices/{n['id']}?back=alert>\n"
            )
            if len(head) + sum(map(len, lines)) + len(block) + 10 > notifier.MAX_LEN and included:
                break
            lines.append(block)
            included.append(i)
        return head.format(n=len(included)) + "".join(lines), included

    def _send(self, ch, message):
        """발송한다 + 예외 1 재발송. (성공 여부, 재시도 횟수, 마지막 오류)"""
        result = None
        for attempt in range(self.max_retry + 1):
            if attempt:
                wait = config.NOTIFY_RETRY_DELAY_SEC * (2 ** (attempt - 1))
                if result and result.get("retry_after"):
                    wait = min(max(wait, result["retry_after"]), 10)
                time.sleep(wait)
            result = notifier.send(ch, message)  # 발송한다(채널, 메시지) : 결과
            if result["ok"]:
                return True, attempt, None
        return False, self.max_retry, result["error"]

    # ---- 알림 설정 화면에서 (UC6 시작 조건: 알림 수신 채널 설정) ----
    def save_channel(self, account_id, address):  # 채널을 저장한다(계정, 주소)
        address = (address or "").strip()
        if not address:
            return False, "empty"
        if not notifier.valid_address(address):  # 주소 형식을 검사한다(주소)
            return False, "invalid"
        channel.save(account_id, notifier.DISCORD, address)  # 저장한다(계정, 종류, 주소)
        return True, None

    def remove_channel(self, account_id):  # 채널을 해제한다(계정)
        channel.remove(account_id)

    def send_test(self, account_id):  # 테스트 메시지를 보낸다(계정) : 결과
        ch = channel.find(account_id)
        if ch is None:
            return {"ok": False, "error": "채널 없음"}
        return notifier.send(
            ch, "**[놓칠뻔] 알림 채널 연결 확인**\n이 채널로 마감이 다가온 지원 가능 공고를 알려 드릴게요."
        )

    def channel_of(self, account_id):  # 채널을 조회한다(계정) : 채널 (주소는 끝 4자만 보이게 가려서)
        ch = channel.find(account_id)
        return None if ch is None else {**ch, "masked": notifier.mask(ch["address"])}

    def history(self, account_id, limit=10):  # 최근 발송 기록을 조회한다(계정) : 기록
        return send_log.recent(account_id, limit)


alerter = NotifyCtl()
