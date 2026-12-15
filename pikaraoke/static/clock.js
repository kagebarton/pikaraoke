// A time as m:ss, or h:mm:ss from an hour up. base.html loads this on every page: the Now
// Playing bar, the playlist's upload lengths and the search preview's bar all show a time.
// A missing, negative or non-numeric time reads 0:00.
window.formatClock = function (seconds) {
  var total = seconds > 0 ? Math.floor(seconds) : 0;
  var h = Math.floor(total / 3600);
  var m = Math.floor(total % 3600 / 60);
  var s = total % 60;
  var two = function (n) { return (n < 10 ? "0" : "") + n; };
  return (h ? h + ":" + two(m) : m) + ":" + two(s);
};
