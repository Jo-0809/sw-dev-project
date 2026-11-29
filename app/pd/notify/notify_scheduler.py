"""<<control>> 알림 스케줄러 — 발송 시각(기본 30분마다)이 되면 알림 제어를 시작한다 (UC6 정상 1, APScheduler).

명세는 '정해진 알림 발송 시각'이다. 품질 시나리오 #3(공지 게시 후 1시간 이내 발송 요청)을 맞추려고
수집 주기와 같은 30분마다 돈다 (수집 30분 + 알림 30분 ≤ 1시간). 한 번 보낸 공고는 다시 보내지 않아서 반복해도 된다.
서버를 켜고 60초 뒤 처음 돈다 (10초 뒤 첫 수집이 끝난 다음).
"""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from ... import config
from .notify_ctl import alerter

INTERVAL_MIN = config.NOTIFY_INTERVAL_MIN  # -발송 시각 (주기, 분)
TIMEZONE = ZoneInfo("Asia/Seoul")
JOB_ID = "notify"
FIRST_RUN_DELAY_SEC = 60


class NotifyScheduler:
    def __init__(self):
        self._scheduler = None

    def start(self):  # 설계 외: 앱 시작 때 켠다
        if self._scheduler or not config.SCHEDULER_ENABLED:
            return
        self._scheduler = BackgroundScheduler(timezone=TIMEZONE)
        self._scheduler.add_job(
            alerter.start,  # 알림 발송을 시작한다()
            "interval",
            minutes=INTERVAL_MIN,
            id=JOB_ID,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(TIMEZONE) + timedelta(seconds=FIRST_RUN_DELAY_SEC),
        )
        self._scheduler.start()
        logging.getLogger("uvicorn").info(
            "알림 스케줄러 시작: %s초 뒤 한 번, 이후 %s분 주기", FIRST_RUN_DELAY_SEC, INTERVAL_MIN
        )

    def next_run(self):  # 설계 외: 시연 패널의 '다음 자동 발송' 표시
        if not self._scheduler:
            return None
        job = self._scheduler.get_job(JOB_ID)
        return job.next_run_time.strftime("%H:%M") if job and job.next_run_time else None

    def stop(self):  # 설계 외: 앱 종료 때 끈다
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None


notify_scheduler = NotifyScheduler()
