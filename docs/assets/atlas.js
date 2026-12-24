/* OM Firmware Atlas — small progressive enhancements for overrides/main.html. The site works without it. */
(function () {
  var root = document.documentElement;

  /* Theme toggle (initial theme is set inline in <head> before paint). */
  document.querySelectorAll('[data-theme-toggle]').forEach(function (button) {
    button.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('atlas-theme', next); } catch (e) {}
    });
  });

  /* Daylight colours, picked in the footer. Dark mode always uses the Darkroom colours, so a pick switches to light. */
  document.querySelectorAll('[data-scheme-picker]').forEach(function (picker) {
    var buttons = Array.from(picker.querySelectorAll('[data-scheme]'));
    function mark() {
      buttons.forEach(function (button) {
        button.setAttribute('aria-pressed', String(button.dataset.scheme === root.getAttribute('data-scheme')));
      });
    }
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        root.setAttribute('data-scheme', button.dataset.scheme);
        root.setAttribute('data-theme', 'light');
        try {
          localStorage.setItem('atlas-scheme', button.dataset.scheme);
          localStorage.setItem('atlas-theme', 'light');
        } catch (e) {}
        mark();
      });
    });
    mark();
    picker.hidden = false;
  });

  /* Mobile menu. */
  var menuButton = document.querySelector('[data-menu-toggle]');
  var nav = document.getElementById('primary-nav');
  if (menuButton && nav) {
    function setMenu(open) {
      nav.classList.toggle('is-open', open);
      menuButton.setAttribute('aria-expanded', String(open));
      menuButton.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    }
    menuButton.addEventListener('click', function (event) {
      var opening = !nav.classList.contains('is-open');
      setMenu(opening);
      if (opening && event.detail === 0) nav.querySelector('a').focus();
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setMenu(false);
        menuButton.focus();
      }
    });
    function dismissMenu(event) {
      if (!nav.contains(event.target) && !menuButton.contains(event.target)) setMenu(false);
    }
    document.addEventListener('pointerdown', dismissMenu);
    document.addEventListener('focusin', dismissMenu);
  }

  /* Punctuation and generation spellings vary. Convert whole generations before
     matching so a search for Mark II cannot return a Mark III through a prefix. */
  function cameraKey(name) {
    var numerals = { i: '1', ii: '2', iii: '3', iv: '4' };
    return name.toLowerCase().replace(/mark|mk/g, '').replace(/[^a-z0-9]/g, '')
      .replace(/(iv|iii|ii|i)$/, function (value) { return numerals[value]; });
  }

  document.querySelectorAll('.camera-finder').forEach(function (finder) {
    var field = finder.querySelector('input');
    var status = finder.querySelector('[role="status"]');
    var links = Array.from(finder.querySelectorAll('[data-names]'));
    function filter() {
      var query = cameraKey(field.value);
      var count = 0;
      links.forEach(function (link) {
        var matches = query && link.dataset.names.split('|').some(function (name) {
          return cameraKey(name).includes(query);
        });
        link.parentElement.hidden = !matches;
        if (matches) count++;
      });
      status.textContent = !query ? '' : count ? count + (count === 1 ? ' camera listed' : ' cameras listed')
        : 'No matching camera in the Atlas. Check the name and generation, or browse the camera directory.';
    }
    field.addEventListener('input', filter);
    field.addEventListener('keydown', function (event) {
      if (event.isComposing) return;
      var matches = links.filter(function (link) { return !link.parentElement.hidden; });
      if (event.key === 'Enter' && matches.length === 1) {
        event.preventDefault();
        matches[0].click();
      } else if (event.key === 'ArrowDown' && matches.length) {
        event.preventDefault();
        matches[0].focus();
      }
    });
    filter();
    finder.hidden = false;
  });

  /* A camera page holds two views, Install and Research. Show one at a time, and open the one a link points into. */
  var views = Array.from(document.querySelectorAll('[data-view]'));
  if (views.length) {
    var tabs = Array.from(document.querySelectorAll('.view-switch a'));
    function targetOf(link) { return document.getElementById(decodeURIComponent(link.hash.slice(1))); }
    function showView(view) {
      views.forEach(function (other) { other.hidden = other !== view; });
      tabs.forEach(function (tab) {
        if (targetOf(tab) === view) tab.setAttribute('aria-current', 'true'); else tab.removeAttribute('aria-current');
      });
      document.querySelectorAll('.doc-toc a').forEach(function (link) {
        var target = targetOf(link);
        link.parentElement.hidden = !!target && !view.contains(target);
      });
    }
    function followHash() {
      var target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
      var view = target && target.closest('[data-view]');
      showView(view || views[0]);
      if (view && target !== view) target.scrollIntoView();
    }
    tabs.forEach(function (tab) {
      tab.addEventListener('click', function (event) {
        event.preventDefault();
        if (location.hash !== tab.hash) history.pushState(null, '', tab.hash);
        showView(targetOf(tab));
      });
    });
    window.addEventListener('hashchange', followHash);
    window.addEventListener('popstate', followHash);
    followHash();
  }

  /* Filters. A bar names the block it filters. Table rows are matched by their column headings, cards by data attributes,
     and a whole group by its own data attribute. Groups with nothing left are hidden. */
  document.querySelectorAll('[data-filter]').forEach(function (bar) {
    var scope = document.getElementById(bar.dataset.filter);
    if (!scope) return;
    var field = bar.querySelector('[data-filter-text]');
    var selects = Array.from(bar.querySelectorAll('[data-filter-by]'));
    var status = bar.querySelector('[data-filter-status]');
    var groups = Array.from(scope.querySelectorAll('[data-filter-group]'));
    var items = Array.from(scope.querySelectorAll('[data-filter-item], tbody tr')).map(function (element) {
      var values = {};
      var table = element.closest('table');
      selects.forEach(function (select) {
        var name = select.dataset.filterBy;
        var group = element.closest('[data-filter-group]');
        var column = table ? Array.from(table.tHead.rows[0].cells).findIndex(function (cell) { return cell.textContent.trim().toLowerCase() === name; }) : -1;
        values[name] = element.dataset[name] ? element.dataset[name].split('|')
          : column >= 0 ? element.cells[column].textContent.trim().split(', ')
          : group && group.dataset[name] ? [group.dataset[name]] : [];
      });
      return { element: element, text: element.textContent.toLowerCase(), values: values };
    });
    function filter() {
      var words = field.value.toLowerCase().split(/\s+/).filter(Boolean);
      var count = 0;
      items.forEach(function (item) {
        var keep = words.every(function (word) { return item.text.includes(word); }) && selects.every(function (select) {
          return !select.value || item.values[select.dataset.filterBy].includes(select.value);
        });
        item.element.hidden = !keep;
        if (keep) count++;
      });
      groups.forEach(function (group) {
        group.hidden = !group.querySelector('tbody tr:not([hidden]), [data-filter-item]:not([hidden])');
      });
      var active = words.length || selects.some(function (select) { return select.value; });
      status.textContent = !active ? '' : count ? count + ' of ' + items.length + ' shown' : 'Nothing matches. Try fewer words or another choice.';
    }
    field.addEventListener('input', filter);
    selects.forEach(function (select) { select.addEventListener('change', filter); });
    bar.hidden = false;
    filter();
  });

  /* Wide tables scroll inside a rounded frame instead of stretching the page. */
  document.querySelectorAll('.prose table').forEach(function (table) {
    if (table.parentElement.classList.contains('table-wrap')) return;
    var wrap = document.createElement('div');
    wrap.className = 'table-wrap';
    table.parentNode.insertBefore(wrap, table);
    wrap.appendChild(table);
  });

  /* Copy buttons on code blocks, for commands and agent prompts. */
  if (navigator.clipboard) {
    document.querySelectorAll('.prose pre').forEach(function (pre) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'copy-btn';
      button.textContent = 'Copy';
      button.addEventListener('click', function () {
        navigator.clipboard.writeText(pre.querySelector('code') ? pre.querySelector('code').innerText : pre.innerText).then(function () {
          button.textContent = 'Copied';
          setTimeout(function () { button.textContent = 'Copy'; }, 1600);
        });
      });
      pre.appendChild(button);
    });
  }

  /* Search dialog: "/" or Ctrl/Cmd+K opens it; the MkDocs search plugin fills the results. */
  var dialog = document.getElementById('search-dialog');
  var input = document.getElementById('mkdocs-search-query');
  function openSearch() {
    if (!dialog || dialog.open) return;
    if (typeof dialog.showModal === 'function') dialog.showModal(); else dialog.setAttribute('open', '');
    if (input) { input.focus(); input.select(); }
  }
  document.querySelectorAll('[data-search-open]').forEach(function (b) { b.addEventListener('click', openSearch); });
  document.addEventListener('keydown', function (event) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable;
    if ((event.key === '/' && !typing) || (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey))) {
      event.preventDefault();
      openSearch();
    }
  });
  if (dialog) {
    var models = dialog.querySelector('.search-models');
    var modelCards = Array.from(models.querySelectorAll('article'));
    var searchResults = dialog.querySelector('.search-results');
    var resultKinds = {
      cameras: 'Camera', mods: 'Mods', research: 'Research', projects: 'Project or tool', releases: 'Release history',
      reference: 'Reference', evidence: 'Test result', capabilities: 'Claim', sources: 'Source'
    };

    function showModelMatches() {
      var query = cameraKey(input.value);
      modelCards.forEach(function (card) {
        card.hidden = !query || !card.dataset.model.split('|').some(function (name) {
          return cameraKey(name) === query;
        });
      });
      models.hidden = modelCards.every(function (card) { return card.hidden; });
    }

    /* Plain-language answers for the words owners use, from atlas_answers in mkdocs.yml. */
    var answers = dialog.querySelector('.search-answers');
    var answerCards = Array.from(answers.querySelectorAll('article'));
    function plainWords(text) {
      return ' ' + text.toLowerCase().replace(/['’]/g, '').replace(/[^a-z0-9]+/g, ' ').trim() + ' ';
    }
    function showAnswers() {
      var query = plainWords(input.value);
      answerCards.forEach(function (card) {
        card.hidden = !card.dataset.words.split('|').some(function (words) { return query.includes(plainWords(words)); });
      });
      answers.hidden = answerCards.every(function (card) { return card.hidden; });
    }

    /* The search plugin lists every page and section that contains any word, by text score alone. Put titles that
       match the query first, then guides, cameras and projects above individual records. Show one entry per page. */
    var pageRank = { cameras: 0, mods: 0, projects: 0, research: 1, capabilities: 2, evidence: 3, reference: 3, releases: 4, sources: 4, library: 5, repos: 5 };
    var SHOWN = 12;
    var CONSIDERED = 150;
    var stopWords = ['the', 'and', 'for', 'how', 'can', 'what', 'with', 'from', 'my', 'to', 'a', 'on', 'in', 'of', 'do', 'i', 'is'];
    var resultsObserver = new MutationObserver(function () { orderResults(); });
    function orderResults() {
      resultsObserver.disconnect();
      var words = plainWords(input.value).trim().split(' ').filter(function (word) { return word && !stopWords.includes(word); });
      var entries = Array.from(searchResults.querySelectorAll('article')).map(function (article, order) {
        var link = article.querySelector('h3 a');
        var path = new URL(link.href).pathname;
        var section = (path.match(/\/views\/([^/]+)/) || [])[1];
        var title = plainWords(link.textContent);
        return {
          article: article, path: path, order: order, section: section, whole: !new URL(link.href).hash,
          kind: section ? resultKinds[section] : /\/knowledge\//.test(path) ? 'Guide' : '',
          titled: words.length && words.every(function (word) { return title.includes(' ' + word); }) ? 0 : 1,
          rank: section in pageRank ? pageRank[section] : 0
        };
      }).filter(function (entry) {
        var keep = entry.order < CONSIDERED;
        if (!keep) entry.article.remove();
        return keep;
      });
      entries.sort(function (a, b) { return a.titled - b.titled || a.rank - b.rank || a.order - b.order; });
      /* When the page's own title matches, link the page rather than whichever of its sections scored best. */
      var wholePages = {};
      entries.forEach(function (entry) { if (entry.whole && !entry.titled) wholePages[entry.path] = entry; });
      var answered = answerCards.filter(function (card) { return !card.hidden; }).map(function (card) { return card.querySelector('a').href; });
      var seen = new Set();
      var shown = [];
      entries.forEach(function (entry) {
        var better = wholePages[entry.path];
        if (seen.has(entry.path) || (better && better !== entry) || answered.includes(entry.article.querySelector('h3 a').href)) {
          entry.article.remove();
          return;
        }
        seen.add(entry.path);
        shown.push(entry);
        if (entry.kind && !entry.article.querySelector('.search-kind')) {
          var label = document.createElement('span');
          label.className = 'search-kind';
          label.textContent = entry.kind;
          entry.article.prepend(label);
        }
        entry.article.hidden = shown.length > SHOWN;
        searchResults.appendChild(entry.article);
      });
      if (shown.length > SHOWN) {
        var more = document.createElement('button');
        more.type = 'button';
        more.className = 'search-more';
        more.textContent = 'Show ' + (shown.length - SHOWN) + ' more';
        more.addEventListener('click', function () {
          shown.forEach(function (entry) { entry.article.hidden = false; });
          more.remove();
          shown[SHOWN].article.querySelector('a').focus();
        });
        searchResults.appendChild(more);
      }
      resultsObserver.observe(searchResults, { childList: true });
    }
    resultsObserver.observe(searchResults, { childList: true });

    input.addEventListener('input', showAnswers);
    input.addEventListener('input', showModelMatches);
    /* A result can be a section of this same page, so close on a followed link too. */
    dialog.addEventListener('click', function (event) { if (event.target === dialog || event.target.closest('a')) dialog.close(); });
    dialog.querySelector('.search-close').addEventListener('click', function () { dialog.close(); });
    dialog.querySelector('form').addEventListener('submit', function (event) {
      event.preventDefault();
      var matches = models.querySelectorAll('article:not([hidden])');
      if (matches.length > 1) {
        matches[0].querySelector('a').focus();
        return;
      }
      var first = matches.length === 1 ? matches[0].querySelector('a')
        : answers.querySelector('article:not([hidden]) a') || searchResults.querySelector('article:not([hidden]) a');
      if (input.value.trim() && first) location.href = first.href;
    });
    var initialQuery = new URLSearchParams(location.search).get('q');
    if (initialQuery !== null) {
      input.value = initialQuery;
      showModelMatches();
      showAnswers();
      openSearch();
    }
  }

  /* Highlight the current section in the "On this page" list. */
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.doc-toc a'));
  if (tocLinks.length && 'IntersectionObserver' in window) {
    var byId = {};
    tocLinks.forEach(function (a) { byId[decodeURIComponent(a.hash.slice(1))] = a; });
    var headings = Object.keys(byId).map(function (id) { return document.getElementById(id); }).filter(Boolean);
    var visible = new Set();
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) visible.add(e.target); else visible.delete(e.target); });
      var current = headings.filter(function (h) { return visible.has(h); })[0];
      if (!current) {
        current = headings.filter(function (h) { return h.getBoundingClientRect().top < 120; }).pop();
      }
      tocLinks.forEach(function (a) { a.classList.remove('is-current'); });
      if (current && byId[current.id]) byId[current.id].classList.add('is-current');
    }, { rootMargin: '-72px 0px -60% 0px' });
    headings.forEach(function (h) { observer.observe(h); });
  }

  /* Filter unverified Discord drafts in reference indexes. */
  var draftFilter = document.querySelector('[data-draft-filter]');
  var draftToggle = document.querySelector('[data-draft-toggle]');
  var draftMarks = Array.prototype.slice.call(document.querySelectorAll('[data-review-status="draft"]'));
  if (draftFilter && draftToggle && draftMarks.length) {
    draftFilter.hidden = false;
    draftToggle.addEventListener('change', function () {
      var show = draftToggle.checked;
      draftMarks.forEach(function (mark) {
        var cell = mark.closest('td');
        var row = mark.closest('tr');
        if (mark.classList.contains('draft-mark') && cell) {
          Array.prototype.slice.call(cell.childNodes).forEach(function (node) {
            if (node.nodeType === 1) node.classList.toggle('is-draft-hidden', !show);
          });
        } else if (row) {
          row.classList.toggle('is-draft-hidden', !show);
        }
      });
    });
  }
})();
