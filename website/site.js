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
  const tour = document.querySelector('#tour');
  const video = tour.querySelector('video');
  const fallback = tour.querySelector('.video-fallback');
  const wide = document.querySelector('.watch');
  const tall = document.querySelector('.phone');
  function showTour(event) {
    if (!tour.showModal || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    // Keep the selected recording playing when the device rotates.
    const portrait = matchMedia('(orientation: portrait)').matches;
    tour.classList.toggle('portrait', portrait);
    fallback.hidden = true;
    fallback.href = portrait ? tall.href : wide.href;
    video.poster = portrait ? '' : video.dataset.poster;
    if (video.src !== fallback.href) video.src = fallback.href;
    tour.showModal();
    video.play().catch(() => { /* Native controls remain available. */ });
  }
  wide.addEventListener('click', showTour);
  tall.addEventListener('click', showTour);
  video.addEventListener('error', () => { fallback.hidden = false; });
  tour.addEventListener('close', () => video.pause());
  tour.addEventListener('click', event => {
    if (event.target === tour) tour.close();
  });

  // Screenshot links continue to navigate to the original without the
  // dialog API or when opened with a keyboard modifier / middle mouse button.
  const imageViewer = document.querySelector('#image-viewer');
  const imageStage = imageViewer.querySelector('.image-viewer-stage');
  const imageClose = imageViewer.querySelector('button');
  let imageTrigger = null;
  function showImage(event) {
    if (!imageViewer.showModal || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || imageViewer.open || tour.open) return;
    const link = event.currentTarget;
    const thumbnail = link.querySelector('img');
    if (!thumbnail) return;
    event.preventDefault();
    imageTrigger = link;
    const original = document.createElement('img');
    original.alt = thumbnail.alt;
    original.src = link.href;
    imageStage.replaceChildren(original);
    imageViewer.showModal();
    imageClose.focus({preventScroll:true});
  }
  document.querySelectorAll('a[data-lightbox]').forEach(link => {
    link.addEventListener('click', showImage);
  });
  imageViewer.addEventListener('close', () => {
    // Close events are asynchronous. Do not clear a newly reopened viewer.
    if (imageViewer.open) return;
    imageStage.replaceChildren();
    const previous = imageTrigger;
    imageTrigger = null;
    previous?.focus({preventScroll:true});
  });
  imageViewer.addEventListener('click', event => {
    if (event.target !== imageViewer) return;
    const bounds = imageViewer.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX >= bounds.right ||
        event.clientY < bounds.top || event.clientY >= bounds.bottom) imageViewer.close();
  });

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
