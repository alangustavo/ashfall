"""Publish the dashboard to the repo's gh-pages branch (GitHub Pages).

Enabled when ASHFALL_PAGES_REPO is set, e.g. git@github.com:owner/ashfall.git.
Authentication is an SSH deploy key with write access to that repo only
(ASHFALL_PAGES_KEY, default ~/.ssh/ashfall_deploy). The branch is rewritten
as a single commit each time, so main's history stays clean.
"""
import logging
import os
import subprocess
import tempfile
from pathlib import Path

from . import report

log = logging.getLogger('ashfall')


def publish(data_dir):
    repo = os.getenv('ASHFALL_PAGES_REPO')
    if not repo:
        return False
    key = os.path.expanduser(os.getenv('ASHFALL_PAGES_KEY', '~/.ssh/ashfall_deploy'))
    env = dict(os.environ, GIT_SSH_COMMAND=f'ssh -i {key} -o IdentitiesOnly=yes -o BatchMode=yes')
    with tempfile.TemporaryDirectory() as tmp:
        report.build(data_dir, tmp)
        Path(tmp, '.nojekyll').touch()
        if os.getenv('ASHFALL_PAGES_CNAME'):        # custom domain: GitHub Pages keeps it only if the branch has it
            Path(tmp, 'CNAME').write_text(os.getenv('ASHFALL_PAGES_CNAME').strip() + '\n', encoding='utf-8')

        def git(*args):
            subprocess.run(['git', *args], cwd=tmp, env=env, check=True, capture_output=True, timeout=120)

        git('init', '-q', '-b', 'gh-pages')
        git('-c', 'user.name=ashfall-bot', '-c', 'user.email=ashfall-bot@users.noreply.github.com',
            'add', '-A')
        git('-c', 'user.name=ashfall-bot', '-c', 'user.email=ashfall-bot@users.noreply.github.com',
            'commit', '-q', '-m', 'dashboard update')
        git('push', '-q', '--force', repo, 'gh-pages')
    log.info('dashboard published to gh-pages')
    return True
