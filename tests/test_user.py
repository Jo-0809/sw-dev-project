"""사용자 패키지 — 계정, 로그인 세션, 시연 계정, 계정 만들기 도구."""

import os

import pytest
import requests
from conftest import BASE


def test_demo_account_changed(server, tmp_path, monkeypatch):
    """흔한 비밀번호(demo/demo1234)는 브라우저가 '유출된 비밀번호'로 경고한다. 시연 계정은 .env 값 또는 무작위."""
    from pathlib import Path

    from app import config, main
    from app.pd.user import account

    assert account.match("demo-t", "Tq7-demo-pw")
    account.set_password("demo", "demo1234")  # 예전 판 DB 흉내
    main.seed()
    assert account.match("demo", "demo1234") is None  # 예전 시연 계정은 더 이상 로그인 안 됨
    assert account.match("demo-t", "Tq7-demo-pw")
    page = requests.get(BASE + "/login")
    # 로그인 화면은 실제 서비스처럼 시연 계정 안내를 보여 주지 않는다 (아이디·비밀번호는 data/demo_account.txt)
    assert page.status_code == 200 and "demo-t" not in page.text and "demo1234" not in page.text
    monkeypatch.setattr(config, "DEMO_PASSWORD", "")
    monkeypatch.setattr(config, "DB_PATH", Path(tmp_path / "x.db"))
    _, p1 = config.demo_credentials()
    _, p2 = config.demo_credentials()
    assert p1 == p2 and len(p1) >= 10 and p1 not in ("demo1234", "test1234")
    assert (tmp_path / "demo_account.txt").exists()


def test_session_expiry_uses_real_clock(server, monkeypatch):
    """DEMO_TODAY로 날짜를 고정해도 로그인 세션은 실제 시각으로 만료된다."""
    from datetime import datetime, timedelta

    from app import config
    from app.pd.user import account, session

    account.set_password("sess", "sess-pw-123")
    aid = account.match("sess", "sess-pw-123")
    token = session.create(aid, auto_login=False)
    assert session.find(token)
    later = datetime.now() + timedelta(days=2)
    monkeypatch.setattr(config, "real_now", lambda: later)
    assert session.find(token) is None


def test_password_change_ends_sessions(server):
    from app.pd.user import account, session

    account.set_password("pwchange", "first-pw-123")
    aid = account.match("pwchange", "first-pw-123")
    token = session.create(aid, auto_login=True)
    account.set_password("pwchange", "first-pw-123")  # 같은 비밀번호: 세션 유지
    assert session.find(token)
    account.set_password("pwchange", "second-pw-456")  # 바뀐 비밀번호: 세션 끊김
    assert session.find(token) is None
    assert account.match("pwchange", "second-pw-456") == aid


def test_create_account_tool_and_login_hint(server, monkeypatch, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    from app.pd.user import account

    root = Path(__file__).resolve().parent.parent
    env = {**os.environ, "DB_PATH": str(tmp_path / "x.db"), "PYTHONUTF8": "1"}
    code = (
        "import getpass,runpy,sys; getpass.getpass=lambda p='': 'pass12345'; "
        f"sys.argv=['create_account.py','admin']; runpy.run_path(r'{root / 'tools' / 'create_account.py'}', "
        "run_name='__main__')"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, encoding="utf-8", cwd=root
    )
    assert "계정을 만들었습니다" in out.stdout, out.stderr
    monkeypatch.setattr(account, "count", lambda: 0)
    assert "아직 계정이 없어요" in requests.get(BASE + "/login").text


def test_main_entry_redirects(server):
    """메인 진입(/): 로그인 안 됨 → 로그인 화면. 메인 화면 = 공고 목록 화면 5-1 (UI 설계서)."""
    r = requests.get(BASE + "/", allow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_signup_then_login(server):
    """회원가입(설계 외, v5 이후 추가): 가입 → 로그인 탭으로 돌아와 아이디가 채워짐 → 그 계정으로 로그인 → 처음이라 프로필 입력."""
    s = requests.Session()
    r = s.get(BASE + "/login?mode=signup")
    assert "회원가입" in r.text and "가입하기" in r.text
    r = s.post(
        BASE + "/signup", data={"login_id": "new-student1", "password": "Signup-pw-2026", "password2": "Signup-pw-2026"}
    )
    assert r.url.endswith("/login?joined=new-student1") and "가입했어요" in r.text and 'value="new-student1"' in r.text
    r = s.post(BASE + "/login", data={"login_id": "new-student1", "password": "Signup-pw-2026"})
    assert "/profile" in r.url


@pytest.mark.parametrize(
    "login_id, pw, pw2, msg",
    [
        ("", "Signup-pw-2026", "Signup-pw-2026", "필수 항목을 입력하세요"),
        ("Bad ID!", "Signup-pw-2026", "Signup-pw-2026", "아이디는 영문 소문자·숫자로 4~20자예요"),
        ("ab", "Signup-pw-2026", "Signup-pw-2026", "아이디는 영문 소문자·숫자로 4~20자예요"),
        ("tester", "Signup-pw-2026", "Signup-pw-2026", "이미 사용 중인 아이디예요"),
        ("new-student2", "short", "short", "비밀번호는 8자 이상이에요"),
        ("new-student3", "Signup-pw-2026", "Other-pw-2026", "비밀번호가 서로 달라요"),
        ("new-student4", "Signup-pw-2026", "", "필수 항목을 입력하세요"),
    ],
)
def test_signup_errors(server, test_account, login_id, pw, pw2, msg):
    """회원가입 오류: 빈칸·아이디 형식·중복·짧은 비밀번호·확인 불일치 → 회원가입 탭에 그대로, 계정은 안 생김."""
    from app.pd.user import account

    before = account.count()
    r = requests.post(BASE + "/signup", data={"login_id": login_id, "password": pw, "password2": pw2})
    assert r.status_code == 200 and msg in r.text and "가입하기" in r.text
    assert account.count() == before
