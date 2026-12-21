// Enhance the same example that readers see on GitHub.
const example = document.querySelector('.sl-markdown-content:has(#install-synapse) .expressive-code');
const copy = example?.querySelector<HTMLButtonElement>('button[data-code]');
const original = copy?.dataset.code;
const agent = Array.from(example?.querySelectorAll('pre span') ?? []).find(span => span.textContent === 'codex');
if (example && copy && original?.endsWith('install codex') && agent) {
  const clients = document.createElement('div');
  clients.className = 'clients';
  clients.setAttribute('role', 'group');
  clients.ariaLabel = 'MCP client';
  for (const [id, label] of Object.entries({ codex: 'Codex', 'claude-code': 'Claude Code', opencode: 'OpenCode' })) {
    const button = document.createElement('button');
    button.textContent = label;
    button.ariaPressed = String(id === 'codex');
    button.addEventListener('click', () => {
      for (const option of clients.querySelectorAll('button')) option.ariaPressed = String(button === option);
      agent.textContent = id;
      copy.dataset.code = original.replace(/codex$/, id);
    });
    clients.append(button);
  }
  example.before(clients);
}
