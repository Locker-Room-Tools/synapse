import guide from '../../docs/index.md?raw';
import { stable } from './releases';

const install = guide.match(/^uv tool install .+$/m)?.[0];
if (!install) throw new Error('Quick start is missing the uv command');

export const groups = {
  install: {
    label: 'Installation',
    options: [
      { id: 'fresh', name: 'Install CLI', file: 'Terminal', code: install,
        hint: 'Requires uv and Python 3.12 or later. Connect your agent after installation.',
        check: 'Run synapse --version in a new terminal. If the command is missing, run uv tool update-shell and reopen the terminal.' },
      { id: 'upgrade', name: 'Upgrade CLI', file: 'Terminal', code: install.replace('install ', 'upgrade ') + '\nsynapse grammars install',
        hint: 'Keep your existing connection. For uv tool installations only. On macOS and Linux, stop old watch sessions for each active project before restarting clients.',
        check: 'Run synapse --version and compare the result with the release you expected.' },
      { id: 'plugin-opencode', name: 'OpenCode plugin', file: 'Terminal',
        code: 'opencode plugin add @locker-room-tools/synapse-opencode',
        hint: 'Requires synapse on PATH. Run synapse grammars install for languages other than C#. Skip this plugin if you already ran synapse install opencode.',
        check: 'Restart OpenCode. Check /mcp for one connected Synapse server and /skills for synapse-code-context.' },
      ...(stable.some(r => r.tag === 'v0.9.0') ? [
        { id: 'plugin-codex', name: 'Codex plugin', file: 'Terminal',
          code: 'codex plugin marketplace add Locker-Room-Tools/synapse\ncodex plugin add synapse@locker-room-tools',
          hint: 'Requires uv. Restart Codex in your project. Skip CLI registration for this client.',
          check: 'Run codex mcp list and look for the Synapse server.' },
        { id: 'plugin-claude', name: 'Claude Code plugin', file: 'Terminal',
          code: 'claude plugin marketplace add Locker-Room-Tools/synapse\nclaude plugin install synapse@locker-room-tools',
          hint: 'Requires uv. Restart Claude Code in your project. Skip CLI registration for this client.',
          check: 'Run claude plugin details synapse@locker-room-tools to verify installation.' },
      ] : []),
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
      check: 'Run synapse doctor --path . --agent ' + id + ' --scope user in the repository to check global setup and test a fresh MCP server. This can build the index.',
    })),
  },
};
