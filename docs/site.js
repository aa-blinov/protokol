// The house style for a landing page.
//
// Three behaviours, and each of them is opt-out rather than opt-in:
// the page remembers that the reader asked for reduced motion, the
// copy button on a command line tells you it worked, and a screenshot
// opens at its own size instead of the width of a card.
//
// Everything here respects prefers-reduced-motion. The standard bans
// motion that cannot be turned off.

(function () {
  'use strict';

  // The reveal rules are scoped to this class, so a page whose script did
  // not load shows everything. It goes on before the page paints.
  document.documentElement.classList.add('js');

  // The copy button. A command line that is hard to copy is a command line
  // nobody runs.
  function setUpCopyButtons() {
    var buttons = document.querySelectorAll('[data-copy]');
    Array.prototype.forEach.call(buttons, function (button) {
      button.addEventListener('click', function () {
        var text = button.getAttribute('data-copy');
        var done = function () {
          var label = button.textContent;
          button.textContent = button.getAttribute('data-copy-label') || 'Copied';
          button.setAttribute('aria-live', 'polite');
          window.setTimeout(function () {
            button.textContent = label;
          }, 1400);
        };

        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(done, function () {});
          return;
        }

        // A page served over plain HTTP has no clipboard API. The old way
        // still works.
        var area = document.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'absolute';
        area.style.left = '-9999px';
        document.body.appendChild(area);
        area.select();
        try {
          document.execCommand('copy');
          done();
        } catch (error) {
          // Nothing to do: the text is on screen either way.
        }
        document.body.removeChild(area);
      });
    });
  }

  // The platform-specific download button. A page that shows a Linux
  // button to a Windows reader is a page that has not been looked at.
  function setUpPlatformButtons() {
    var buttons = document.querySelectorAll('[data-os]');
    if (!buttons.length) {
      return;
    }

    var platform = 'unknown';
    var agent = navigator.userAgent.toLowerCase();
    if (agent.indexOf('win') !== -1) {
      platform = 'windows';
    } else if (agent.indexOf('mac') !== -1 || agent.indexOf('darwin') !== -1) {
      platform = 'macos';
    } else if (agent.indexOf('linux') !== -1 || agent.indexOf('x11') !== -1) {
      platform = 'linux';
    }

    Array.prototype.forEach.call(buttons, function (button) {
      var wanted = button.getAttribute('data-os');
      if (wanted === platform) {
        button.removeAttribute('hidden');
      } else {
        button.setAttribute('hidden', 'hidden');
      }
    });
  }

  // Sections that come in when they scroll into view. With reduced motion
  // they are simply there from the start.
  function setUpReveal() {
    var items = document.querySelectorAll('.reveal');
    if (!items.length) {
      return;
    }

    var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (reduced.matches || !('IntersectionObserver' in window)) {
      Array.prototype.forEach.call(items, function (item) {
        item.classList.add('is-visible');
      });
      return;
    }

    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -10% 0px' });

    Array.prototype.forEach.call(items, function (item) {
      observer.observe(item);
    });
  }


  // A screenshot opens whole. Every shot is a link to its own file, so the page
  // works without this script; here the link opens a view over the page instead,
  // which keeps the reader's place and gives the picture the whole window.
  function setUpLightbox() {
    var links = document.querySelectorAll('.shot-open');
    if (!links.length) {
      return;
    }

    var box = document.createElement('div');
    box.className = 'lightbox';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('hidden', 'hidden');

    var picture = document.createElement('img');
    picture.alt = '';

    var note = document.createElement('p');
    note.setAttribute('aria-live', 'polite');

    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'button button-ghost lightbox-close';
    close.textContent = 'Close';
    close.setAttribute('aria-label', 'Close the screenshot');

    // A phone shows a 2560 px picture at 390 px, and no caption explains a turn
    // label at that size. The file itself opens in the browser's own viewer, where
    // a pinch zooms.
    var file = document.createElement('a');
    file.className = 'lightbox-file';
    file.target = '_blank';
    file.rel = 'noopener';
    file.textContent = 'Open the file';

    box.appendChild(picture);
    box.appendChild(note);
    box.appendChild(file);
    box.appendChild(close);
    document.body.appendChild(box);

    var opener = null;

    function hide() {
      box.setAttribute('hidden', 'hidden');
      document.documentElement.classList.remove('is-zoomed');
      picture.removeAttribute('src');
      note.textContent = '';
      if (opener) {
        opener.focus();
        opener = null;
      }
    }

    function show(link, image) {
      opener = link;
      picture.src = link.getAttribute('href');
      file.href = link.getAttribute('href');
      picture.alt = image ? image.alt : '';
      // The alt text is the description a reader who cannot see the picture gets;
      // under the picture it is the caption the sighted reader needs as well.
      note.textContent = picture.alt;
      box.removeAttribute('hidden');
      document.documentElement.classList.add('is-zoomed');
      // Without preventScroll the browser scrolls the close button into view on a
      // phone, and the picture opens at its bottom edge.
      close.focus({ preventScroll: true });
    }

    Array.prototype.forEach.call(links, function (link) {
      link.addEventListener('click', function (event) {
        var image = link.querySelector('img');
        // Cmd or Ctrl click is a request for a new tab, which is the browser's job.
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) {
          return;
        }
        event.preventDefault();
        show(link, image);
      });
    });

    close.addEventListener('click', hide);

    box.addEventListener('click', function (event) {
      // The picture and the caption are the dialog; the ground around them closes it.
      if (event.target === box) {
        hide();
      }
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && !box.hasAttribute('hidden')) {
        hide();
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      setUpCopyButtons();
      setUpPlatformButtons();
      setUpReveal();
      setUpLightbox();
    });
  } else {
    setUpCopyButtons();
    setUpPlatformButtons();
    setUpReveal();
    setUpLightbox();
  }
})();
