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
                            stderr=subprocess.DEVNULL if cmd[0] != sys.executable else None)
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
        started = await req(owner, 'negotiation.start', idempotency_key=key)
        assert started['eventCount'] == 0, started
        args = dict(property_id='p-rate', value=30, expected_property_revision=0, idempotency_key='offer-1')
        first = await req(user, 'negotiation.propose', **args)
        assert first['eventCount'] == 1, first
        view = await req(owner, 'negotiation.get')
        rate = view['properties']['p-rate']
        offered_value = rate.get('activeValue', rate.get('value'))
        proposer = rate.get('activeProposerPrincipalId', rate.get('proposerPrincipalId'))
        check('B4 owner sees offered rate before accepting', offered_value == 30 and proposer == 'candidate', rate)

        extra = await req(owner, 'negotiation.get', unexpected='typo')
        check('B5 unknown argument rejected', bool(extra.get('_error')), extra.get('message', 'accepted'))

        conflict = await req(user, 'negotiation.propose', **{**args, 'value': 31})
        check('B3 key conflict has a distinct code', 'IDEMPOTENCY_CONFLICT' in conflict.get('message', ''), conflict)

        accepted = await req(owner, 'negotiation.accept', property_id='p-rate', proposal_revision=1,
                             expected_property_revision=1, idempotency_key='accept-1')
        assert accepted['eventCount'] == 2, accepted
        replay = await req(user, 'negotiation.propose', **args)
        check('B3 delayed retry returns original result', replay == first, [first['revision'], replay['revision']])

        hours = dict(property_id='p-hours', value=20, expected_property_revision=0, idempotency_key='offer-1')
        proposed = await req(owner, 'negotiation.propose', **hours)
        check('B3 another actor can use their own key', proposed.get('eventCount') == 3,
              proposed.get('message', proposed.get('revision')))
        assert proposed.get('eventCount') == 3, proposed
        accepted = await req(user, 'negotiation.accept', property_id='p-hours', proposal_revision=1,
                             expected_property_revision=1, idempotency_key='accept-2')
        assert accepted['eventCount'] == 4, accepted
        done = await req(owner, 'negotiation.complete', expected_session_revision=4, idempotency_key='complete-1')
        assert done['eventCount'] == 5 and done['status'] == 'COMPLETE', done

        draft_args = dict(draft_id='review-draft', draft_version=1, idempotency_key='compose-1')
        one = await req(owner, 'draft.compose', **draft_args)
        assert one['status'] == 'COMPLETE' and one['draftVersion'] == 1, one
        two = await req(owner, 'draft.compose', **{**draft_args, 'draft_version': 2})
        read = await req(user, 'draft.get')
        check('B2 conflict leaves version 1 unchanged',
              'IDEMPOTENCY_CONFLICT' in two.get('message', '') and read.get('draftVersion') == 1,
              [two.get('message', two.get('draftVersion')), read.get('draftVersion')])

        start_replay = await req(owner, 'negotiation.start', idempotency_key=key)
        after = await req(user, 'negotiation.get')
        after_draft = await req(user, 'draft.get')
        check('B1 retrying start keeps all five events', start_replay == started and done == after,
              [(x['status'], x['eventCount']) for x in (done, after)] + [after_draft.get('status')])
    return len(problems)


def main():
    if not (ppam / 'tests/ci_http_server.php').is_file():
        raise SystemExit('Run from a directory containing CLM and CLM-PPAM')
    with tempfile.TemporaryDirectory() as sessions:
        php_port = port()
        env = dict(os.environ, PYTHONPATH=str(clm), PYTHONDONTWRITEBYTECODE='1',
                   PPAM_CI_SERVICE_TOKEN=secrets.token_hex(16),
                   PPAM_INTERNAL_URL=f'http://127.0.0.1:{php_port}/internal/v1',
                   NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
        with serve([env.get('PHP_BIN', 'php'), '-d', f'session.save_path={sessions}', '-S',
                    f'127.0.0.1:{php_port}', 'tests/ci_http_server.php'], ppam, env, php_port):
            for attempt in ('original', 'additional'):
                mcp_port = port()
                client.MCP_URL = f'http://127.0.0.1:{mcp_port}/mcp'
                env['CLM_PPAM_MCP_PORT'] = str(mcp_port)
                with serve([sys.executable, '-B', '-m', 'tools.mcp_server.ppam_ci_server'], clm, env, mcp_port):
                    if attempt == 'original':
                        asyncio.run(client.run(include_counterproposal=False))
                    else:
                        return int(asyncio.run(checks()) > 0)


if __name__ == '__main__':
    sys.exit(main())
