/* OM Firmware Atlas — the home page's camera, map and film looks. Everything reads and links without it. */
(function () {
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');

  /* Run a one-time movement when its part of the page comes into view. */
  function whenSeen(element, start) {
    if (!('IntersectionObserver' in window)) return;
    var watcher = new IntersectionObserver(function (entries) {
      if (!entries[0].isIntersecting) return;
      start();
      watcher.disconnect();
    }, { threshold: .3 });
    watcher.observe(element);
  }

  /* The camera: arrows and OK step through the screens. It goes round once by itself, unless someone touches it. */
  document.querySelectorAll('[data-camera-back]').forEach(function (camera) {
    var slides = camera.querySelectorAll('[data-slide]');
    var captions = camera.querySelectorAll('[data-caption]');
    var dial = camera.querySelector('[data-dial]');
    var captionBox = camera.querySelector('.cam-captions');
    var current = 0, turns = 0, touched = false, visible = true;
    if (slides.length < 2) return;
    function show(step) {
      slides[current].hidden = captions[current].hidden = true;
      current = (current + step + slides.length) % slides.length;
      slides[current].hidden = captions[current].hidden = false;
      turns += step;
      dial.style.transform = 'rotate(' + turns * 60 + 'deg)';
    }
    function stop() { touched = true; captionBox.setAttribute('aria-live', 'polite'); }
    camera.querySelector('[data-camera-keys]').hidden = false;
    camera.querySelectorAll('[data-step]').forEach(function (button) {
      button.addEventListener('click', function () { stop(); show(Number(button.dataset.step)); });
    });
    camera.addEventListener('focusin', stop);
    camera.addEventListener('pointerdown', stop);
    camera.addEventListener('keydown', function (event) {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      show(event.key === 'ArrowRight' ? 1 : -1);
    });
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) { visible = entries[0].isIntersecting; }).observe(camera);
    }
    captionBox.setAttribute('aria-live', 'off');
    var timer = setInterval(function () {
      if (touched || turns >= slides.length) { stop(); clearInterval(timer); return; }
      if (visible && !still.matches && !document.hidden && !camera.matches(':hover')) show(1);
    }, 6000);
  });

  /* The map: pins are links. Hovering or typing in the finder picks them out. */
  var map = document.querySelector('.home-map');
  if (map) {
    var pins = Array.from(map.querySelectorAll('.map-pin'));
    var card = map.querySelector('[data-map-card]');
    var describe = function (pin) {
      card.hidden = !pin;
      if (!pin) return;
      card.textContent = '';
      [['strong', pin.dataset.name], ['span', pin.dataset.detail], ['div', pin.dataset.summary]].forEach(function (part) {
        var element = document.createElement(part[0]);
        element.textContent = part[1];
        card.append(element);
      });
    };
    pins.forEach(function (pin) {
      pin.addEventListener('pointerenter', function () { describe(pin); });
      pin.addEventListener('focus', function () { describe(pin); });
    });
    /* atlas.js decides what matches; the map follows the links that it leaves showing. */
    var field = map.querySelector('.camera-finder input');
    var results = Array.from(map.querySelectorAll('.finder-results [data-names]'));
    if (field) field.addEventListener('input', function () {
      var matches = results.filter(function (link) { return !link.parentElement.hidden; })
        .map(function (link) { return link.dataset.names; });
      pins.forEach(function (pin) {
        var match = matches.includes(pin.dataset.names);
        pin.classList.toggle('is-match', match);
        pin.classList.toggle('is-dimmed', Boolean(field.value.trim()) && !match);
      });
    });
    whenSeen(map.querySelector('.map'), function () { map.classList.add('is-drawing'); });
  }

  /* Film looks: tap a hanging print to put it beside the original. */
  document.querySelectorAll('[data-films]').forEach(function (films) {
    var prints = films.querySelectorAll('[data-look]');
    var line = films.querySelector('.print-line');
    whenSeen(line, function () { line.classList.add('is-swinging'); });
    prints.forEach(function (print) {
      print.addEventListener('click', function () {
        prints.forEach(function (other) { other.setAttribute('aria-pressed', String(other === print)); });
        films.querySelector('[data-look-image]').src = print.querySelector('img').src;
        films.querySelector('[data-look-name]').textContent = print.dataset.name;
        films.querySelector('[data-look-note]').textContent = print.dataset.note;
      });
    });
  });
})();
