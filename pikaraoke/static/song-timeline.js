// Song Info's alignment timeline (song_info.html): the filter buttons, taps on the bar and on a
// line, and the marker beside the bar of the lines on screen. The server draws the bar and the
// list. Loaded once by the SPA; the page calls songTimeline on each visit.
window.songTimeline = function (root) {
  var side = root.querySelector('.tl-side');
  var ring = side.querySelector('.tl-ring');
  var range = side.querySelector('.tl-range');
  var tap = side.querySelector('.tl-tap');
  var list = root.querySelector('.tl-list');
  if (!list) return; // no doubtful line: the bar alone, with nothing to do
  var none = list.querySelector('.tl-none');
  var rows = Array.from(list.querySelectorAll('.tl-row'));
  var length = Number(side.dataset.length);
  var onScreen = new Set();
  var marked = null;

  function listed(row) {
    return !root.classList.contains('hide-' + row.dataset.kind);
  }

  // Where ``seconds`` falls along the bar, as a CSS percentage.
  function along(seconds) {
    return (100 * seconds / length) + '%';
  }

  function drawRing() {
    rows.forEach(function (row) { row.classList.toggle('is-marked', row === marked); });
    ring.hidden = !(marked && listed(marked));
    if (ring.hidden) return;
    var start = Number(marked.dataset.start);
    ring.style.top = 'calc(' + along(start) + ' - 3px)';
    ring.style.height = 'max(9px, calc(' + along(marked.dataset.end - start) + ' + 5px))';
  }

  function drawRange() {
    var seen = rows.filter(function (row) { return onScreen.has(row) && listed(row); });
    range.hidden = !seen.length;
    if (range.hidden) return;
    var start = Number(seen[0].dataset.start);
    range.style.top = along(start);
    range.style.height = along(seen[seen.length - 1].dataset.end - start);
  }

  function draw() {
    var shown = rows.filter(listed);
    // Lines that follow one another within 4 s stay together; a longer break opens a gap.
    shown.forEach(function (row, i) {
      var apart = i > 0 && row.dataset.start - shown[i - 1].dataset.end >= 4;
      row.style.marginTop = apart ? '12px' : '';
    });
    none.classList.toggle('is-hidden', shown.length > 0);
    drawRing();
    drawRange();
  }

  root.querySelectorAll('.tl-chip').forEach(function (chip) {
    chip.addEventListener('click', function () {
      var hidden = root.classList.toggle('hide-' + chip.dataset.kind);
      chip.setAttribute('aria-pressed', String(!hidden));
      draw();
    });
  });

  rows.forEach(function (row) {
    row.addEventListener('click', function () {
      marked = row;
      drawRing();
    });
  });

  tap.addEventListener('click', function (e) {
    var shown = rows.filter(listed);
    if (!shown.length) return;
    var box = tap.getBoundingClientRect();
    var at = (e.clientY - box.top) / box.height * length;
    // From the tap to the row's mark, so a long line's mark takes its own taps; 0 anywhere on it.
    function gap(row) {
      return Math.max(row.dataset.start - at, at - row.dataset.end, 0);
    }
    marked = shown.reduce(function (best, row) {
      var nearer = gap(row) - gap(best) ||
        Math.abs(row.dataset.start - at) - Math.abs(best.dataset.start - at);
      return nearer < 0 ? row : best;
    });
    marked.scrollIntoView({ block: 'center' });
    drawRing();
  });

  // A line under the stuck nav bar is not on screen. The observer goes with its rows when the
  // SPA replaces the page, so nothing is left listening.
  var covered = document.querySelector('.navbar').getBoundingClientRect().bottom;
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) onScreen.add(entry.target);
      else onScreen.delete(entry.target);
    });
    drawRange();
  }, { rootMargin: '-' + Math.round(covered) + 'px 0px 0px 0px' });
  rows.forEach(function (row) { observer.observe(row); });

  draw();
};
