"""Run from a parent directory containing sibling CLM and CLM-PPAM checkouts."""
import asyncio
import contextlib
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

root = Path.cwd()
clm, ppam = root / 'CLM', root / 'CLM-PPAM'
sys.path.insert(0, str(clm))
from tests import test_ppam_mcp_e2e as client


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def serve(cmd, cwd, env, bind_port):
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.DEVNULL,
                            stderr=None)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError(f'{cmd[0]} failed to start, exit {proc.returncode}')
            try:
                with socket.create_connection(('127.0.0.1', bind_port), timeout=.2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Local test service not ready')
        yield
    finally:
        if proc.poll() is not None:
            print(f'Service process exited during test: {cmd!r}, exit={proc.returncode}', file=sys.stderr)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


async def checks():
    problems = []

    def check(name, passed, actual):
        print('PASS' if passed else 'FAIL', name, actual)
        if not passed:
            problems.append(name)

    async with contextlib.AsyncExitStack() as stack:
        owner = await client.connect(stack, 'project-token')
        user = await client.connect(stack, 'candidate-token')

        async def req(who, action, **args):
            return await client.call(who, 'ppam.' + action, args)

        key = 'review-start'
        started = await req(owner, 'negotiation.start', ranking_run_id=client.RANKING_RUN_ID,
                            matching_run_id=client.MATCHING_RUN_ID, idempotency_key=key)
        session_id = started['sessionId']
        assert started['eventCount'] == 0, started
        args = dict(session_id=session_id, property_id='p-rate', value=30, expected_property_revision=0, idempotency_key='offer-1')
        first = await req(user, 'negotiation.propose', **args)
        assert first['eventCount'] == 1, first
        view = await req(owner, 'negotiation.get', session_id=session_id)
        rate = view['properties']['p-rate']
        offered_value = rate.get('activeValue', rate.get('value'))
        proposer = rate.get('activeProposerPrincipalId', rate.get('proposerPrincipalId'))
        check('B4 owner sees offered rate before accepting', offered_value == 30 and proposer == 'candidate', rate)

        extra = await req(owner, 'negotiation.get', session_id=session_id, unexpected='typo')
        check('B5 unknown argument rejected', bool(extra.get('_error')), extra.get('message', 'accepted'))

        conflict = await req(user, 'negotiation.propose', **{**args, 'value': 31})
        check('B3 key conflict has a distinct code', 'IDEMPOTENCY_CONFLICT' in conflict.get('message', ''), conflict)

        accepted = await req(owner, 'negotiation.accept', session_id=session_id, property_id='p-rate', proposal_revision=1,
                             expected_property_revision=1, idempotency_key='accept-1')
        assert accepted['eventCount'] == 2, accepted
        replay = await req(user, 'negotiation.propose', **args)
        check('B3 delayed retry returns original result', replay == first, [first['revision'], replay['revision']])

        hours = dict(session_id=session_id, property_id='p-hours', value=20, expected_property_revision=0, idempotency_key='offer-1')
        proposed = await req(owner, 'negotiation.propose', **hours)
        check('B3 another actor can use their own key', proposed.get('eventCount') == 3,
              proposed.get('message', proposed.get('revision')))
        assert proposed.get('eventCount') == 3, proposed
        accepted = await req(user, 'negotiation.accept', session_id=session_id, property_id='p-hours', proposal_revision=1,
                             expected_property_revision=1, idempotency_key='accept-2')
        assert accepted['eventCount'] == 4, accepted
        done = await req(owner, 'negotiation.complete', session_id=session_id, expected_session_revision=4, idempotency_key='complete-1')
        assert done['eventCount'] == 5 and done['status'] == 'COMPLETE', done

        draft_args = dict(session_id=session_id, draft_id='review-draft', draft_version=1, idempotency_key='compose-1')
        one = await req(owner, 'draft.compose', **draft_args)
        assert one['status'] == 'COMPLETE' and one['draftVersion'] == 1, one
        two = await req(owner, 'draft.compose', **{**draft_args, 'draft_version': 2})
        read = await req(user, 'draft.get', draft_id='review-draft', draft_version=1)
        check('B2 conflict leaves version 1 unchanged',
              'IDEMPOTENCY_CONFLICT' in two.get('message', '') and read.get('draftVersion') == 1,
              [two.get('message', two.get('draftVersion')), read.get('draftVersion')])

        start_replay = await req(owner, 'negotiation.start', ranking_run_id=client.RANKING_RUN_ID,
                                 matching_run_id=client.MATCHING_RUN_ID, idempotency_key=key)
        after = await req(user, 'negotiation.get', session_id=session_id)
        after_draft = await req(user, 'draft.get', draft_id='review-draft', draft_version=1)
        check('B1 retrying start keeps all five events', start_replay == started and done == after,
              [(x['status'], x['eventCount']) for x in (done, after)] + [after_draft.get('status')])
    return len(problems)


def main():
    php = os.environ.get('PHP_BIN', 'php')
    if not (ppam / 'tests/mcp_e2e_fixture.php').is_file():
        raise SystemExit('Run from a directory containing CLM and CLM-PPAM')

    with tempfile.TemporaryDirectory() as root_dir:
        db_path = str(Path(root_dir) / 'ppam.sqlite')
        fixture = subprocess.run(
            [php, str(ppam / 'tests/mcp_e2e_fixture.php'), db_path],
            cwd=ppam, check=True, capture_output=True, text=True,
        )
        fixture_values = {}
        for line in fixture.stdout.splitlines():
            if '=' in line:
                name, value = line.split('=', 1)
                fixture_values[name] = value
        client.ROLE_ASSIGNMENT_ID = fixture_values.get('PPAM_CI_ROLE_ASSIGNMENT_ID', '')
        client.REQUIREMENT_PROFILE_ID = fixture_values.get('PPAM_CI_REQUIREMENT_PROFILE_ID', '')
        client.EVALUATION_INSTANT = fixture_values.get('PPAM_CI_EVALUATION_INSTANT', '')
        if not client.ROLE_ASSIGNMENT_ID or not client.REQUIREMENT_PROFILE_ID or not client.EVALUATION_INSTANT:
            raise RuntimeError('Durable PPAM source fixture did not return source snapshot identifiers.')
        print('Using persisted PPAM source fixture:', client.ROLE_ASSIGNMENT_ID, client.REQUIREMENT_PROFILE_ID)

        php_port = port()
        service_token = secrets.token_hex(32)
        identity_secret = secrets.token_hex(32)
        env = dict(
            os.environ,
            PYTHONPATH=str(clm),
            PYTHONDONTWRITEBYTECODE='1',
            PPAM_DB_PATH=db_path,
            PPAM_SERVICE_TOKEN=service_token,
            PPAM_IDENTITY_HMAC_SECRET=identity_secret,
            PPAM_DIAGNOSTICS='1',
            PPAM_INTERNAL_URL=f'http://127.0.0.1:{php_port}',
            NO_PROXY='127.0.0.1,localhost',
            no_proxy='127.0.0.1,localhost',
        )
        with serve([
            php, '-S', f'127.0.0.1:{php_port}', '-t',
            str(ppam / 'public'), str(ppam / 'public/index.php'),
        ], ppam, env, php_port):
            for attempt in ('original', 'additional'):
                mcp_port = port()
                client.MCP_URL = f'http://127.0.0.1:{mcp_port}/mcp'
                env['CLM_PPAM_MCP_PORT'] = str(mcp_port)
                with serve(
                    [sys.executable, '-B', '-m', 'tools.mcp_server.ppam_ci_server'],
                    clm, env, mcp_port,
                ):
                    if attempt == 'original':
                        asyncio.run(client.run(include_counterproposal=True))
                    else:
                        return int(asyncio.run(checks()) > 0)
    return 0


if __name__ == '__main__':
    sys.exit(main())
