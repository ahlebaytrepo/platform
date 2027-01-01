// A picture in an article opens larger over the page, with its caption. A click anywhere, or Escape, closes it.
const box = document.createElement('dialog');
box.className = 'zoom';
box.innerHTML = '<form method="dialog"><button>Close</button></form><img alt=""><p></p>';
document.body.append(box);
const large = box.querySelector('img'), under = box.querySelector('p');
box.addEventListener('click', () => box.close());

for (const picture of document.querySelectorAll('.article figure img')) {
  const open = () => {
    const figure = picture.closest('figure');
    const label = picture.closest('figure > div > span');  // one of two pictures side by side
    large.src = picture.currentSrc || picture.src;
    large.alt = picture.alt;
    under.innerHTML = figure.querySelector('figcaption')?.innerHTML ?? '';
    if (label) under.append(` (${label.textContent.trim()})`);
    box.showModal();
  };
  picture.tabIndex = 0;
  picture.setAttribute('role', 'button');
  picture.addEventListener('click', open);
  picture.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    open();
  });
}
