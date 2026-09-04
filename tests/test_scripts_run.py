"""
Tests that the command-line scripts can actually be started.

The scripts live in scripts/ but import lockss_common from the repo root, and
Python puts only the script's own directory on sys.path when a file is run
directly. Nothing else in this suite can catch that: pytest.ini adds the root
to the path, so an in-process import succeeds even when
``python scripts/foo.py`` cannot start at all.

Each script is run as a real subprocess with a blank LOCKSS_TITLEDB_URL, which
beats any local .env and stops the script at its own configuration check --
before it can reach the network.
"""

import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ('add_aus_to_nodes.py', 'update_param99.py')


@pytest.mark.parametrize('name', SCRIPTS)
def test_script_starts_and_reports_its_own_configuration_error(name, tmp_path):
    script = ROOT / 'scripts' / name

    env = {k: v for k, v in os.environ.items() if not k.startswith('LOCKSS_')}
    # A space survives the "is it set?" check and beats the .env file, then
    # strips to empty -- so the script always stops at its configuration check.
    env['LOCKSS_TITLEDB_URL'] = ' '

    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert 'ModuleNotFoundError' not in result.stderr, (
        f'{name} cannot import the shared module when run directly:\n{result.stderr}'
    )
    assert result.returncode == 2, (
        f'expected exit 2 for a configuration problem, got {result.returncode}\n'
        f'stdout: {result.stdout}\nstderr: {result.stderr}'
    )
    assert 'LOCKSS_TITLEDB_URL' in result.stderr
