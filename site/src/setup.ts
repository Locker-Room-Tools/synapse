import guide from '../../docs/index.md?raw';

const install = guide.match(/^uv tool install .+$/m)?.[0];
if (!install) throw new Error('Quick start is missing the uv command');

export const groups = {
  install: {
    label: 'Package',
    options: [
      { id: 'fresh', name: 'Fresh install', file: 'Terminal', code: install,
        hint: 'Requires uv and Python 3.12 or later. Connect your agent after installation.',
        check: 'Run synapse --version in a new terminal. If the command is missing, run uv tool update-shell and reopen the terminal.' },
      { id: 'upgrade', name: 'Upgrade', file: 'Terminal', code: install.replace('install ', 'install --upgrade ') + '\nsynapse grammars install',
        hint: 'For existing uv installations. Refresh each configured agent after the upgrade.',
        check: 'Run synapse --version and compare the result with the release you expected.' },
    ],
  },
  ignore: {
    label: 'Project type',
    options: [['Web', 'dist/\ncoverage/'], ['Python', '.venv/\n__pycache__/'], ['Go', 'bin/\nvendor/']].map(([name, code]) => ({
      id: name.toLowerCase(), name, code, file: '.synapseignore',
      hint: 'Keep existing rules. Append only the paths you want to exclude.',
      check: 'Confirm that the file is in the workspace root and the patterns leave all required source files visible.',
    })),
  },
  client: {
    label: 'MCP client',
    options: [['codex', 'Codex'], ['claude-code', 'Claude Code'], ['opencode', 'OpenCode']].map(([id, name]) => ({
      id, name, file: 'Terminal', code: 'synapse install ' + id,
      hint: 'Restart ' + name + ' in your repository after setup.',
      check: 'Run synapse doctor --path . --agent ' + id + ' in the repository to check the connection.',
    })),
  },
};
