/* The film on the start page: it plays by itself without sound. "Play with
   sound" starts it from the beginning. People who asked their computer for
   less motion see a still picture and start it themselves. */
(function () {
  function start() {
    var film = document.getElementById("film");
    if (!film || film.dataset.ready) return;
    film.dataset.ready = "1";
    var sound = document.querySelector('[data-film="sound"]'), pause = document.querySelector('[data-film="pause"]');
    function label() {
      sound.textContent = film.muted ? "Play with sound" : "Sound off";
      pause.textContent = film.paused ? "Play" : "Pause";
    }
    film.muted = true;                       // (a page that was swapped in doesn't take it from the attribute)
    sound.addEventListener("click", function () {
      film.muted = !film.muted;
      if (!film.muted) film.currentTime = 0;
      film.play();
      label();
    });
    pause.addEventListener("click", function () { if (film.paused) film.play(); else film.pause(); });
    film.addEventListener("play", label);
    film.addEventListener("pause", label);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      film.removeAttribute("autoplay");
      film.pause();
    } else {
      var p = film.play();
      if (p) p.catch(label);
    }
    label();
  }
  document.addEventListener("page-shown", start);
  start();
})();
