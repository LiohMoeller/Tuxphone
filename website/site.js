function detect(locales, saved, preferred) {
  for (const tag of [saved, ...preferred]) {
    const language = tag?.toLowerCase().split(/[-_]/)[0];
    if (locales.includes(language)) return language;
  }
  return 'en';
}

if (typeof document !== 'undefined') {
  const picker = document.querySelector('.language-picker');
  const toggle = document.querySelector('#language');
  const menu = document.querySelector('#language-menu');
  const items = [...menu.querySelectorAll('button')];
  const key = 'tuxphone.locale';
  const visit = url => location.replace(url + location.search + location.hash);
  if (document.body.hasAttribute('data-root')) {
    let saved;
    try { saved = localStorage.getItem(key); } catch {}
    visit(detect(items.map(b=>b.lang), saved, navigator.languages || [navigator.language]) + '/');
  }
  function openMenu(open) {
    menu.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) menu.querySelector('[aria-checked=true]').focus();
  }
  toggle.onclick = () => openMenu(menu.hidden);
  items.forEach(item => item.onclick = () => {
    try { localStorage.setItem(key, item.lang); } catch {}
    visit('../' + item.lang + '/');
  });
  picker.addEventListener('keydown', e => {
    if (e.key === 'Escape') { openMenu(false); toggle.focus(); }
    if (['ArrowDown','ArrowUp','Home','End'].includes(e.key)) {
      e.preventDefault();
      if (menu.hidden) return openMenu(true);
      const next = items.indexOf(document.activeElement) + (e.key === 'ArrowDown' ? 1 : -1);
      items[e.key === 'Home' ? 0 : e.key === 'End' ? items.length-1 : (next+items.length)%items.length].focus();
    }
  });
  for (const event of ['click','focusin']) document.addEventListener(event, e => {
    if (!picker.contains(e.target)) openMenu(false);
  });
} else module.exports = detect;
