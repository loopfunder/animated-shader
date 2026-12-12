// The film and the live cards share the foreground. Pausing the render
// scheduler preserves each card's camera, playback mode and frozen frame.
export function connectFilm(page, film, suspend) {
  const update = () => suspend(page.visibilityState === 'hidden' || Boolean(film && !film.paused && !film.ended && !film.error));
  const stop = () => {
    if (film && !film.paused) film.pause();
    update();
  };
  page.addEventListener('visibilitychange', () => {
    if (page.visibilityState === 'hidden') stop();
    else update();
  });
  for (const event of ['play', 'pause', 'ended', 'emptied']) film?.addEventListener(event, update);
  film?.addEventListener('error', stop);
  update();
  return stop;
}
