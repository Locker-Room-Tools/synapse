import { bindSetup } from '@locker-room-tools/web-kit/setup';
for (const template of document.querySelectorAll<HTMLTemplateElement>('template[data-guide]')) {
  document.getElementById(template.dataset.guide!)?.replaceChildren(template.content);
}
for (const setup of document.querySelectorAll<HTMLElement>('[data-setup]')) {
  bindSetup(setup, {
    onSelect(id) {
      const cli = document.getElementById('cli-setup');
      if (setup.dataset.setup === 'install' && cli) cli.hidden = id.startsWith('plugin-');
    },
  });
}

const sidebar = document.querySelector('.right-sidebar-panel .sl-container');
if (sidebar && document.querySelector('[data-setup]')) {
  const summary = document.createElement('div');
  summary.className = 'setup-summary';
  summary.setAttribute('data-pagefind-ignore', '');
  summary.innerHTML = '<strong>Your setup</strong><dl></dl>';
  const list = summary.querySelector('dl')!;
  sidebar.append(summary);
  function syncSummary() {
    list.replaceChildren();
    for (const choice of document.querySelectorAll<HTMLButtonElement>('[data-setup] button[aria-pressed="true"]')) {
      if (choice.closest('[hidden]')) continue;
      const term = document.createElement('dt');
      const value = document.createElement('dd');
      term.textContent = choice.parentElement!.ariaLabel;
      value.textContent = choice.textContent;
      list.append(term, value);
    }
  }
  syncSummary();
  document.addEventListener('click', event => {
    if (event.target instanceof Element && event.target.closest('[data-setup] button[value]')) syncSummary();
  });
}
