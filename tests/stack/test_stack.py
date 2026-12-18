"""Self-tests for the stand-ins. Run: api/.venv/bin/python -m pytest tests/stack -q"""

import json
import os
import signal
import smtplib
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from email.message import EmailMessage
from pathlib import Path

import asyncpg
import boto3  # type: ignore[import-untyped]
import pytest
from botocore.config import Config  # type: ignore[import-untyped]
from fake_clamd import EICAR

RUN = Path(__file__).with_name("run.py")
ORIGIN = "http://localhost:5173"
Env = dict[str, str]
PDF = {"Content-Type": "application/pdf"}  # urllib's default is a form type, which moto parses away


def start(tmp: Path, *args: str) -> tuple[subprocess.Popen[str], Env]:
    env_file = tmp / "stack.env"
    proc = subprocess.Popen(
        [sys.executable, RUN, "--random-ports", "--env-file", env_file, *args],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    assert proc.stdout
    lines = []
    for line in proc.stdout:
        lines.append(line)
        if "stack ready" in line:
            return proc, dict(e.split("=", 1) for e in env_file.read_text().splitlines())
    raise AssertionError("stack did not start:\n" + "".join(lines))


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Env]:
    proc, values = start(tmp_path_factory.mktemp("stack"))
    yield values
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(30) == 0


def http(url: str, method: str = "GET", data: bytes | None = None, headers: Env | None = None):  # type: ignore[no-untyped-def]
    return urllib.request.urlopen(urllib.request.Request(url, data, headers or {}, method=method), timeout=10)


def aws(env: Env, service: str):  # type: ignore[no-untyped-def]
    return boto3.client(
        service, endpoint_url=env["AWS_ENDPOINT_URL"], region_name="ap-south-1",
        aws_access_key_id="testing", aws_secret_access_key="testing",
        config=Config(signature_version="s3v4") if service == "s3" else None,
    )  # fmt: skip


def clamd(env: Env, command: bytes, chunks: list[bytes] | None = None) -> bytes:
    with socket.create_connection((env["INSUREIT_CLAMAV_HOST"], int(env["INSUREIT_CLAMAV_PORT"])), 10) as s:
        s.sendall(command)
        if chunks is not None:
            for c in chunks:
                s.sendall(struct.pack(">I", len(c)) + c)
            s.sendall(struct.pack(">I", 0))
        reply = b""
        while part := s.recv(4096):
            reply += part
        return reply


# --- health -------------------------------------------------------------------------------------


def test_readyz_covers_every_stand_in(env: Env) -> None:
    body = json.load(http(env["E2E_MAIL_URL"] + "/readyz"))
    assert body == {"aws": "ok", "smtp": "ok", "clamd": "ok", "postgres": "ok"}


def test_only_dummy_aws_credentials_are_handed_out(env: Env) -> None:
    assert {env[k] for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")} == {
        "testing"
    }
    assert env["AWS_ENDPOINT_URL"].startswith("http://127.0.0.1:")


# --- clamd --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "reply"), [(b"zPING\0", b"PONG\0"), (b"nPING\n", b"PONG\n"), (b"PING\n", b"PONG\n")]
)
def test_clamd_ping(env: Env, command: bytes, reply: bytes) -> None:
    assert clamd(env, command) == reply


def test_clamd_reports_clean_data(env: Env) -> None:
    assert clamd(env, b"zINSTREAM\0", [b"%PDF-1.7 ordinary", b"file"]) == b"stream: OK\0"


def test_clamd_does_not_flag_a_near_miss(env: Env) -> None:
    assert clamd(env, b"zINSTREAM\0", [EICAR[:-1], b"?"]) == b"stream: OK\0"


@pytest.mark.parametrize("split", [0, 1, 34, 67, 68])
def test_clamd_finds_eicar_wherever_the_chunks_split(env: Env, split: int) -> None:
    data = b"%PDF-1.7\n" + EICAR + b"\n%%EOF"
    at = 9 + split
    reply = clamd(env, b"zINSTREAM\0", [data[:at], data[at:]])
    assert reply == b"stream: Eicar-Test-Signature FOUND\0"


def test_clamd_scans_a_25_mb_file(env: Env) -> None:
    chunk = b"\x00" * (1024 * 1024)
    assert clamd(env, b"zINSTREAM\0", [chunk] * 25) == b"stream: OK\0"
    assert b"FOUND" in clamd(env, b"zINSTREAM\0", [chunk] * 24 + [EICAR])


def test_clamd_rejects_unknown_commands(env: Env) -> None:
    assert clamd(env, b"zSHUTDOWN\0") == b"UNKNOWN COMMAND\0"


# --- mail ---------------------------------------------------------------------------------------


def test_mail_round_trip(env: Env) -> None:
    http(env["E2E_MAIL_URL"] + "/api/v1/messages", "DELETE")
    message = EmailMessage()
    message["From"] = "Company A <clm-token@claims.test>"
    message["To"], message["Cc"] = "Surveyor <surveyor@insurer.test>", "coordinator@company.test"
    message["Subject"], message["Message-ID"] = "Claim papers ₹1,20,000", "<m1@claims.test>"
    message.set_content("Your code is 123456")
    message.add_alternative("<p>Your code is 123456</p>", subtype="html")
    message.add_attachment(b"%PDF-1.7 x", maintype="application", subtype="pdf", filename="letter.pdf")
    with smtplib.SMTP(env["INSUREIT_SMTP_HOST"], int(env["INSUREIT_SMTP_PORT"]), timeout=10) as smtp:
        smtp.send_message(
            message, to_addrs=["surveyor@insurer.test", "coordinator@company.test", "bcc@company.test"]
        )

    base = env["E2E_MAIL_URL"] + "/api/v1"
    listing = json.load(http(base + "/messages"))
    assert listing["total"] == 1
    summary = listing["messages"][0]
    assert summary["To"] == [{"Name": "Surveyor", "Address": "surveyor@insurer.test"}]
    assert summary["Cc"][0]["Address"] == "coordinator@company.test"
    assert summary["Bcc"][0]["Address"] == "bcc@company.test"
    assert (summary["Subject"], summary["MessageID"]) == ("Claim papers ₹1,20,000", "m1@claims.test")

    detail = json.load(http(f"{base}/message/{summary['ID']}"))
    assert "123456" in detail["Text"]
    assert "<p>" in detail["HTML"]
    assert detail["Attachments"][0]["FileName"] == "letter.pdf"
    part = http(f"{base}/message/{summary['ID']}/part/{detail['Attachments'][0]['PartID']}")
    assert part.read() == b"%PDF-1.7 x"

    http(base + "/messages", "DELETE")
    assert json.load(http(base + "/messages"))["total"] == 0


def test_mail_unknown_message_is_404(env: Env) -> None:
    with pytest.raises(urllib.error.HTTPError, match="404"):
        http(env["E2E_MAIL_URL"] + "/api/v1/message/nope")


# --- S3 and SQS ---------------------------------------------------------------------------------


def test_presigned_put_then_get(env: Env) -> None:
    s3 = aws(env, "s3")
    where = {"Bucket": env["INSUREIT_S3_BUCKET_FILES"], "Key": "quarantine/g/1/c/2/x"}
    http(s3.generate_presigned_url("put_object", where, 300), "PUT", b"hello", PDF)
    assert http(s3.generate_presigned_url("get_object", where, 300)).read() == b"hello"


def test_bucket_cors_allows_only_the_app_origin(env: Env) -> None:
    def preflight(origin: str) -> str | None:
        headers = {"Origin": origin, "Access-Control-Request-Method": "PUT"}
        try:
            allowed = http(env["E2E_S3_URL"] + "/quarantine/x", "OPTIONS", headers=headers).headers
        except urllib.error.HTTPError as error:
            allowed = error.headers
        value: str | None = allowed.get("Access-Control-Allow-Origin")
        return value

    assert preflight(ORIGIN) == ORIGIN
    assert preflight("http://evil.test") != "http://evil.test"


def test_known_gap_moto_ignores_presigned_expiry_and_signature(env: Env) -> None:
    """Records why expiry cannot be proven here. If moto starts checking, update docs/test-plan.md."""
    s3 = aws(env, "s3")
    where = {"Bucket": env["INSUREIT_S3_BUCKET_FILES"], "Key": "g/1/c/2/gap"}
    s3.put_object(**where, Body=b"still served")
    url = s3.generate_presigned_url("get_object", where, 1)
    time.sleep(2.1)
    assert http(url).read() == b"still served"
    assert http(url.replace("X-Amz-Signature=", "X-Amz-Signature=0")).read() == b"still served"


def test_queue_delivers_and_moves_poison_messages_to_the_dlq(env: Env) -> None:
    sqs, url = aws(env, "sqs"), env["INSUREIT_SQS_JOBS_QUEUE_URL"]
    sqs.send_message(QueueUrl=url, MessageBody="poison")
    for _ in range(5):
        got = sqs.receive_message(QueueUrl=url, VisibilityTimeout=0)["Messages"]
        assert got[0]["Body"] == "poison"
    assert "Messages" not in sqs.receive_message(QueueUrl=url)
    dead = sqs.receive_message(QueueUrl=url + "-dlq")["Messages"]
    assert dead[0]["Body"] == "poison"


# --- PostgreSQL ---------------------------------------------------------------------------------


async def _roles(env: Env) -> None:
    for key in ("INSUREIT_DATABASE_URL", "INSUREIT_WORKER_DATABASE_URL"):
        conn = await asyncpg.connect(env[key].replace("+asyncpg", ""))
        row = await conn.fetchrow("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert row is not None
        assert tuple(row) == (False, False)
        assert await conn.fetchval("SELECT to_regclass('public.audit_log') IS NOT NULL")
        await conn.close()


def test_database_is_migrated_and_app_roles_cannot_bypass_rls(env: Env) -> None:
    import asyncio

    asyncio.run(_roles(env))


# --- start and stop -----------------------------------------------------------------------------


def _pg_port(values: Env) -> int:
    return int(values["INSUREIT_DATABASE_URL"].rsplit(":", 1)[1].split("/")[0])


def _listening(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_signal_stops_everything_it_started_and_nothing_else(tmp_path: Path, env: Env, sig: int) -> None:
    proc, mine = start(tmp_path)
    idle = socket.create_connection(
        ("127.0.0.1", int(mine["INSUREIT_CLAMAV_PORT"]))
    )  # must not block shutdown
    ports = [_pg_port(mine), *(int(mine[f"INSUREIT_{n}_PORT"]) for n in ("SMTP", "CLAMAV"))]
    ports += [int(mine[k].split(":")[2].split("/")[0]) for k in ("AWS_ENDPOINT_URL", "E2E_MAIL_URL")]
    assert all(map(_listening, ports))
    proc.send_signal(sig)
    assert proc.wait(30) == 0
    idle.close()
    assert not any(map(_listening, ports))
    assert not (tmp_path / "stack.env").exists()
    assert http(env["E2E_MAIL_URL"] + "/readyz").status == 200  # the other stack is untouched


def _run(*args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, RUN, *args], capture_output=True, text=True, timeout=60, env=os.environ | extra
    )


def test_command_mode_passes_settings_and_exit_code() -> None:
    script = "import os, sys; print('key=' + os.environ['AWS_ACCESS_KEY_ID']); sys.exit(7)"
    done = _run(
        "--random-ports", "--no-postgres", "--", sys.executable, "-c", script, AWS_ACCESS_KEY_ID="real"
    )
    assert done.returncode == 7
    assert "key=testing" in done.stdout


def test_stopping_also_ends_the_commands_children(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    proc, _ = start(tmp_path, "--no-postgres", "--", "sh", "-c", f"sleep 300 & echo $! > {pid_file}; wait")
    for _ in range(50):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        time.sleep(0.1)
    pid = int(pid_file.read_text())
    proc.send_signal(signal.SIGTERM)
    proc.wait(30)
    time.sleep(0.2)
    state = Path(f"/proc/{pid}/stat")
    assert not state.exists() or state.read_text().split()[2] == "Z"


def test_port_in_use_is_refused_and_the_owner_left_alone() -> None:
    with socket.socket() as owner:
        owner.bind(("127.0.0.1", 0))
        owner.listen()
        port = owner.getsockname()[1]
        done = _run("--no-postgres", "--clamd-port", str(port))
        assert done.returncode == 1
        assert f"port {port} (clamd) is already in use" in done.stderr
        assert _listening(port)


def test_refuses_production() -> None:
    assert _run(INSUREIT_ENV="production").returncode == 2
