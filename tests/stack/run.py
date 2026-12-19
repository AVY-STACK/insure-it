#!/usr/bin/env python3
"""TEST ONLY. One command that starts local stand-ins for everything the app needs outside Docker.

    api/.venv/bin/python tests/stack/run.py                 # run until Ctrl+C
    api/.venv/bin/python tests/stack/run.py -- <command>    # run <command> against it, then shut down

Starts: S3 and SQS (moto), a mail sink, a clamd stand-in and a private, empty PostgreSQL 16 with the
migrations applied. All listen on 127.0.0.1 only. Everything except PostgreSQL runs inside this one
process. Shutdown ends this process, its PostgreSQL and the command it was given, and nothing else.

Nothing here proves AWS, ClamAV or Mailpit behaviour: docs/test-plan.md section 5 lists the gaps.
"""

import argparse
import asyncio
import contextlib
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["MOTO_DISABLE_GLOBAL_CORS"] = "1"  # so that the bucket's own CORS rules are what is tested

import asyncpg
import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from fake_clamd import FakeClamd
from mail_sink import Checks, MailSink
from moto.server import ThreadedMotoServer

HOST = "127.0.0.1"
REGION = "ap-south-1"
ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "api"
FILES_BUCKET = "insureit-files"
QUEUES = ("jobs", "mail-events", "inbound-mail")  # as in infra/local/elasticmq.conf
DATABASE = "insureit"
# Same defaults as the real services, so local settings match Docker Compose.
PORTS = {"aws": 5566, "smtp": 1025, "mail-http": 8025, "clamd": 3310, "postgres": 55442}


class StackError(Exception):
    pass


def free_ports() -> dict[str, int]:
    with contextlib.ExitStack() as held:  # held together, so that no two are the same
        sockets = {name: held.enter_context(socket.socket()) for name in PORTS}
        for s in sockets.values():
            s.bind((HOST, 0))
        return {name: int(s.getsockname()[1]) for name, s in sockets.items()}


def require_free(ports: dict[str, int]) -> None:
    for name, port in ports.items():
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
            except OSError as exc:
                raise StackError(
                    f"port {port} ({name}) is already in use. Nothing was stopped. "
                    f"Use --{name}-port or --random-ports."
                ) from exc


class Aws:
    """S3 and SQS served by moto with fixed dummy credentials."""

    def __init__(self, port: int, app_origin: str) -> None:
        self.url, self._origin = f"http://{HOST}:{port}", app_origin
        self._server = ThreadedMotoServer(HOST, port, verbose=False)
        self._client_args = {
            "endpoint_url": self.url,
            "region_name": REGION,
            "aws_access_key_id": "testing",
            "aws_secret_access_key": "testing",
            "config": Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 1}, proxies={}),
        }
        self.queue_urls: dict[str, str] = {}

    def start(self) -> None:
        self._server.start()
        s3 = boto3.client("s3", **self._client_args)
        s3.create_bucket(Bucket=FILES_BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        s3.put_bucket_versioning(Bucket=FILES_BUCKET, VersioningConfiguration={"Status": "Enabled"})
        rule = {
            "AllowedOrigins": [self._origin],
            "AllowedMethods": ["GET", "PUT"],
            "AllowedHeaders": ["*"],
            "ExposeHeaders": ["ETag"],
        }
        s3.put_bucket_cors(Bucket=FILES_BUCKET, CORSConfiguration={"CORSRules": [rule]})
        sqs = boto3.client("sqs", **self._client_args)
        for name in QUEUES:
            dlq = sqs.create_queue(QueueName=f"{name}-dlq")["QueueUrl"]
            got = sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])
            policy = f'{{"deadLetterTargetArn":"{got["Attributes"]["QueueArn"]}","maxReceiveCount":"5"}}'
            created = sqs.create_queue(QueueName=name, Attributes={"RedrivePolicy": policy})
            self.queue_urls[name] = created["QueueUrl"]

    def check(self) -> None:
        boto3.client("s3", **self._client_args).head_bucket(Bucket=FILES_BUCKET)
        sqs = boto3.client("sqs", **self._client_args)
        sqs.get_queue_attributes(QueueUrl=self.queue_urls["jobs"], AttributeNames=["QueueArn"])

    def stop(self) -> None:
        self._server.stop()


class Postgres:
    """A private server in its own new folder and port. Never touches the shared one on 55432."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._dir = Path(tempfile.mkdtemp(prefix="insureit-stack-pg-"))
        self._env = os.environ | {"PG_PORT": str(port), "PG_DIR": str(self._dir)}

    def url(self, role: str) -> str:
        return f"postgresql+asyncpg://{role}@{HOST}:{self._port}/{DATABASE}"

    def start(self) -> None:
        run = subprocess.run(
            [API / "scripts/dev_db.sh"],
            env=self._env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        if run.returncode:
            raise StackError(f"PostgreSQL did not start:\n{run.stderr}")

    async def _connect(self, db: str) -> asyncpg.Connection:
        return await asyncpg.connect(host=HOST, port=self._port, user="postgres", database=db, timeout=5)

    async def create_database(self) -> None:
        admin = await self._connect("postgres")
        await admin.execute(f"CREATE DATABASE {DATABASE} OWNER app_owner")
        await admin.close()
        owner = await self._connect(DATABASE)
        await owner.execute("ALTER SCHEMA public OWNER TO app_owner")
        await owner.close()

    async def check(self) -> None:
        conn = await self._connect(DATABASE)
        try:
            await conn.execute("SELECT 1")
        finally:
            await conn.close()

    def stop(self) -> None:
        """Stops the server only through the pid file in this run's own folder."""
        pid_file = self._dir / "data" / "postmaster.pid"
        if pid_file.exists():
            pid = int(pid_file.read_text().splitlines()[0])
            os.kill(pid, signal.SIGINT)  # "fast" shutdown: disconnects clients, then exits cleanly
            for _ in range(100):
                if not pid_file.exists():
                    break
                time.sleep(0.1)
            else:
                raise StackError(f"PostgreSQL (pid {pid}) did not stop; its files stay in {self._dir}")
        shutil.rmtree(self._dir)


async def check_smtp(port: int) -> None:
    reader, writer = await asyncio.open_connection(HOST, port)
    try:
        if not (await reader.readline()).startswith(b"220"):
            raise StackError("no SMTP greeting")
        writer.write(b"QUIT\r\n")
        await reader.readline()
    finally:
        writer.close()


async def check_clamd(port: int) -> None:
    reader, writer = await asyncio.open_connection(HOST, port)
    try:
        writer.write(b"zPING\0")
        if await reader.readuntil(b"\0") != b"PONG\0":
            raise StackError("no PONG")
    finally:
        writer.close()


def app_environment(
    ports: dict[str, int], aws: Aws, postgres: Postgres | None, origin: str
) -> dict[str, str]:
    env = {
        # The AWS_* values replace any real credentials in the caller's shell (decision D-005).
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION,
        "AWS_ENDPOINT_URL": aws.url,
        "AWS_EC2_METADATA_DISABLED": "true",
        "INSUREIT_ENV": "local",
        "INSUREIT_APP_ORIGIN": origin,
        # Names as in docker-compose.yml.
        "INSUREIT_S3_BUCKET_FILES": FILES_BUCKET,
        "INSUREIT_S3_ENDPOINT_URL": aws.url,
        "INSUREIT_S3_PUBLIC_ENDPOINT_URL": aws.url,
        "INSUREIT_SQS_ENDPOINT_URL": aws.url,
        "INSUREIT_SQS_JOBS_QUEUE_URL": aws.queue_urls["jobs"],
        "INSUREIT_SQS_MAIL_EVENTS_QUEUE_URL": aws.queue_urls["mail-events"],
        "INSUREIT_CLAMAV_HOST": HOST,
        "INSUREIT_CLAMAV_PORT": str(ports["clamd"]),
        "INSUREIT_SMTP_HOST": HOST,
        "INSUREIT_SMTP_PORT": str(ports["smtp"]),
        "E2E_MAIL_URL": f"http://{HOST}:{ports['mail-http']}",
        "E2E_S3_URL": f"{aws.url}/{FILES_BUCKET}",
    }
    if postgres:
        env["INSUREIT_DATABASE_URL"] = postgres.url("app_user")
        env["INSUREIT_WORKER_DATABASE_URL"] = postgres.url("app_worker")
        env["INSUREIT_OWNER_DATABASE_URL"] = postgres.url("app_owner")
    return env


async def migrate(env: dict[str, str]) -> None:
    run = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "alembic", "upgrade", "head", cwd=API, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )  # fmt: skip
    output, _ = await run.communicate()
    if run.returncode:
        raise StackError(f"migrations failed (use --no-migrate to skip them):\n{output.decode()}")


async def run_command(command: list[str], env: dict[str, str], stop: asyncio.Event) -> int:
    """Runs the command in its own process group, so that its children are ended with it."""
    child = await asyncio.create_subprocess_exec(*command, env=env, start_new_session=True)
    finished, stopped = asyncio.create_task(child.wait()), asyncio.create_task(stop.wait())
    await asyncio.wait({finished, stopped}, return_when=asyncio.FIRST_COMPLETED)
    stopped.cancel()
    for sig in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, sig)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(asyncio.shield(finished), 10)
            break
    code = await finished
    return code if code >= 0 else 128 - code


async def serve(args: argparse.Namespace, ports: dict[str, int]) -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with contextlib.AsyncExitStack() as cleanup:  # undone in reverse order, also after a failure
        postgres = None
        if not args.no_postgres:
            postgres = Postgres(ports["postgres"])
            cleanup.callback(postgres.stop)
            await asyncio.to_thread(postgres.start)
            await postgres.create_database()

        aws = Aws(ports["aws"], args.app_origin)
        cleanup.callback(aws.stop)
        await asyncio.to_thread(aws.start)

        clamd = FakeClamd()
        cleanup.callback(clamd.stop)
        await clamd.start(HOST, ports["clamd"])

        async def check_aws() -> None:
            await asyncio.to_thread(aws.check)

        checks: Checks = {
            "aws": check_aws,
            "smtp": lambda: check_smtp(ports["smtp"]),
            "clamd": lambda: check_clamd(ports["clamd"]),
        }
        if postgres:
            checks["postgres"] = postgres.check
        sink = MailSink(checks)
        smtp_server = await loop.create_server(sink.smtp, HOST, ports["smtp"])
        cleanup.callback(smtp_server.close)

        env = app_environment(ports, aws, postgres, args.app_origin)
        child_env = {k: v for k, v in os.environ.items() if k != "AWS_PROFILE"} | env
        if postgres and not args.no_migrate:
            await migrate(child_env)
        for name, check in checks.items():
            try:
                await check()
            except Exception as exc:
                raise StackError(f"{name} failed its health check: {exc}") from exc
        # Started last: once /readyz answers 200, every stand-in is up and migrations are done.
        await sink.start_http(HOST, ports["mail-http"])
        cleanup.push_async_callback(sink.stop_http)

        if args.env_file:
            args.env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
            cleanup.callback(args.env_file.unlink, missing_ok=True)
        print(f"TEST-ONLY stack ready. Health: http://{HOST}:{ports['mail-http']}/readyz", flush=True)
        if args.command:
            return await run_command(args.command, child_env, stop)
        for key, value in env.items():
            print(f"  {key}={value}", flush=True)
        await stop.wait()
    print("TEST-ONLY stack stopped.", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="TEST ONLY local stand-ins for Insure-IT.")
    for name, port in PORTS.items():
        parser.add_argument(f"--{name}-port", type=int, default=port, metavar="PORT")
    parser.add_argument("--random-ports", action="store_true", help="use free ports, for parallel runs")
    parser.add_argument("--no-postgres", action="store_true")
    parser.add_argument("--no-migrate", action="store_true", help="leave the database empty")
    parser.add_argument("--app-origin", default="http://localhost:5173", help="origin allowed by bucket CORS")
    parser.add_argument("--env-file", type=Path, help="write the app's settings here while running")
    parser.add_argument("command", nargs="*", help="run this after --, then shut down")
    args = parser.parse_args()
    if os.environ.get("INSUREIT_ENV") == "production":
        parser.error("refusing to start test stand-ins with INSUREIT_ENV=production")
    logging.getLogger("werkzeug").setLevel(logging.WARNING)  # moto logs every request otherwise
    chosen = {n: getattr(args, f"{n.replace('-', '_')}_port") for n in PORTS}
    ports = free_ports() if args.random_ports else chosen
    try:
        require_free({n: p for n, p in ports.items() if not (args.no_postgres and n == "postgres")})
        return asyncio.run(serve(args, ports))
    except StackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
