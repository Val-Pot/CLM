"""Exercise 100-candidate PPAM ranking through the default CLM HTTP client."""
import asyncio
from dataclasses import replace
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess as sp
import sys
import tempfile
import httpx
import json
import time
import socket
from contextlib import contextmanager

root = Path.cwd()
here = Path(__file__).resolve().parent
ppam = root / "CLM-PPAM"
sys.path.insert(0, str(root / "CLM"))
from tests.review.check_bridge import serve, port
from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.ppam_internal_client import PPAMApplicationClient, PPAMClientConfig, PPAMClientError

php = os.environ.get("PHP_BIN", "php")
buyer = VerifiedExternalIdentity("https://review.example/", "buyer")
failed = 0


def check(label, ok, **info):
    global failed
    print("PASS" if ok else "FAIL", label, info)
    failed += int(not ok)


def payload(ids, props, name):
    rules = [dict(propertyId=p, weight=1, matchScoreBasisPoints=10000,
                  mismatchScoreBasisPoints=0, missingTreatment="SCORE",
                  missingScoreBasisPoints=0) for p in props]
    return dict(matchingRunIds=ids, rankingProfile=dict(
        profileId=name, version=1, requirementProfileId="profile",
        requirementProfileVersion=1, minimumCoverageBasisPoints=1, rules=rules,
    ))


async def probes(config, database, ids):
    records = []

    async def record(response):
        records.append((response.status_code, len(await response.aread())))

    async with httpx.AsyncClient(trust_env=False, event_hooks={"response": [record]}, timeout=60) as http:
        ordinary = PPAMApplicationClient(config, http_client=http)
        expanded = PPAMApplicationClient(replace(config, max_response_bytes=4_194_304), http_client=http)

        async def send(route, body, key=None, client=ordinary):
            before = len(records)
            try:
                result = await client.call(route, body, buyer, idempotency_key=key)
            except PPAMClientError as error:
                if len(records) != before + 1:
                    raise
                return {"error": error.code}
            assert len(records) == before + 1 and records[-1][0] == 200
            return result

        assert len(ids) == 100

        for count in (30, 100):
            key = f"skills-{count}"
            body = payload(ids, [f"skill-{i + 1}" for i in range(count)], key)
            initial = await send("ranking/run", body, key)
            replay = await send("ranking/run", body, key)
            db = sqlite3.connect(database)
            try:
                rows = db.execute(
                    "SELECT r.run_id FROM ppam_ranking_runs r "
                    "JOIN ppam_persisted_ranking_runs p USING(run_id) "
                    "WHERE r.idempotency_key=?", (key,),
                ).fetchall()
            finally:
                db.close()
            assert len(rows) == 1
            query = {"runId": rows[0][0]}
            read = await send("ranking/get", query)
            large = await send("ranking/get", query, client=expanded)
            observed = records[-4:]
            verdicts = [item.get("error", len(item.get("candidates", [])))
                        for item in (initial, replay, read, large)]
            assert len(large["candidates"]) == 100
            assert all(len(candidate["contributions"]) == count for candidate in large["candidates"])
            check(f"rank-100x{count}", verdicts == [100] * 4,
                  HTTP_bytes=observed, run_retry_get_largeGet=verdicts, stored=len(rows))


@contextmanager
def serve_with_diagnostics(command, cwd, environment, bind_port, log_path):
    with open(log_path, "w+", encoding="utf-8") as log:
        process = sp.Popen(command, cwd=cwd, env=environment,
                           stdout=log, stderr=sp.STDOUT, text=True)
        try:
            ready = False
            for _ in range(200):
                if process.poll() is not None:
                    break
                try:
                    with socket.create_connection(("127.0.0.1", bind_port), timeout=0.1):
                        ready = True
                        break
                except OSError:
                    time.sleep(0.05)
            if not ready:
                log.flush()
                log.seek(0)
                raise RuntimeError("PPAM PHP server did not become ready: " + log.read())
            yield process, log
        except BaseException:
            log.flush()
            log.seek(0)
            diagnostic = log.read()
            status = process.poll()
            raise RuntimeError(
                f"PPAM PHP server diagnostics (exit={status}): " + diagnostic
            )
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except sp.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def main():
    with tempfile.TemporaryDirectory(prefix="clm-ppam-large-ranking-") as directory:
        database = str(Path(directory) / "temporary.sqlite")
        fixture = sp.run(
            [php, str(here / "batch.php"), "--seed", database],
            cwd=ppam, check=True, capture_output=True, text=True,
        )
        seeded = json.loads(fixture.stdout)
        ids = seeded["matchingRunIds"]
        if len(ids) != 100:
            raise RuntimeError("Expected 100 persisted MatchingRuns from the isolated fixture.")
        print("Prepared persisted 100-candidate MatchingBatch:", seeded["batchId"])
        token, secret = secrets.token_hex(32), secrets.token_hex(32)
        port_number = port()
        config = PPAMClientConfig(f"http://127.0.0.1:{port_number}", token, secret.encode())
        environment = dict(
            os.environ, PPAM_DB_PATH=database, PPAM_SERVICE_TOKEN=token,
            PPAM_IDENTITY_HMAC_SECRET=secret,
            PPAM_DIAGNOSTICS='1',
        )
        log_path = str(Path(directory) / "ppam-http.log")
        with serve_with_diagnostics(
            [php, "-d", "display_errors=1", "-d", "log_errors=1",
             "-d", "memory_limit=1024M", "-d", "max_execution_time=120",
             "-S", f"127.0.0.1:{port_number}", "-t", "public", "public/index.php"],
            ppam, environment, port_number, log_path,
        ):
            asyncio.run(probes(config, database, ids))
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
