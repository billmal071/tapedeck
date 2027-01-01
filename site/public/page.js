// The instructions start on the visitor's own system.
const platform = `${navigator.userAgentData?.platform ?? ''} ${navigator.platform} ${navigator.userAgent}`;
if (/Android|iPhone|iPad/i.test(platform) || (/Mac/.test(platform) && navigator.maxTouchPoints > 1)) document.querySelector('.phone').hidden = false;
else if (/Win/.test(platform)) document.getElementById('windows').checked = true;
else if (/Linux|X11/.test(platform)) document.getElementById('linux').checked = true;

document.querySelector('#try span').hidden = false;
for (const button of document.querySelectorAll('.line button')) {
  button.hidden = false;
  button.addEventListener('click', async () => {
    const code = button.previousElementSibling;
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = 'Copied';
    } catch {
      getSelection().selectAllChildren(code);
      button.textContent = 'Selected';
    }
    setTimeout(() => { button.textContent = 'Copy'; }, 2000);
  });
}

// The demo is as tall as what is in it, so the page has one scrollbar.
const demo = document.getElementById('demo');
function fit() {
  const { body } = demo.contentDocument;
  new demo.contentWindow.ResizeObserver(() => { demo.style.height = `${body.offsetHeight}px`; }).observe(body);
}
if (demo.contentDocument?.readyState === 'complete' && demo.contentDocument.getElementById('links')) fit();
else demo.addEventListener('load', fit);
