for (const template of document.querySelectorAll<HTMLTemplateElement>('template[data-guide]')) {
  document.getElementById(template.dataset.guide!)?.replaceChildren(template.content);
}
const params = new URLSearchParams(location.search);
const guide = document.querySelector<HTMLAnchorElement>('#quick-install .guide');
for (const setup of document.querySelectorAll<HTMLElement>('[data-setup]')) {
  const group = setup.dataset.setup!;
  const controls = setup.querySelector<HTMLElement>('[role="group"]')!;
  const buttons = Array.from(controls.querySelectorAll('button'));
  const panels = setup.querySelectorAll<HTMLElement>('[data-option]');
  function select(id: string) {
    for (const button of buttons) button.ariaPressed = String(button.value === id);
    for (const panel of panels) panel.hidden = panel.dataset.option !== id;
    const cli = document.getElementById('cli-setup');
    if (group === 'install' && cli) cli.hidden = id.startsWith('plugin-');
    if (guide) guide.search = new URLSearchParams({ [group]: id }).toString();
  }
  for (const button of buttons) button.addEventListener('click', () => select(button.value));
  const requested = params.get(group);
  select(buttons.find(button => button.value === requested)?.value ?? buttons[0].value);
  controls.hidden = false;
  for (const panel of panels) {
    const copy = panel.querySelector<HTMLButtonElement>('.copy')!;
    const code = panel.querySelector('code')!;
    const status = copy.querySelector('span')!;
    copy.hidden = false;
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(code.textContent ?? '');
        status.textContent = 'Copied';
      } catch {
        window.getSelection()?.selectAllChildren(code);
        status.textContent = 'Selected';
      }
      setTimeout(() => { status.textContent = 'Copy'; }, 1800);
    });
  }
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
