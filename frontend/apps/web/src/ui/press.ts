// A press of the main mouse button lasts until that button is released, wherever: releasing another button meanwhile
// does not end it. The click the release makes comes in the same task as the release, before `then` runs.
export function afterMainRelease(then: () => void) {
  const released = (event: MouseEvent) => {
    if (event.button !== 0) return;
    window.removeEventListener('mouseup', released);
    setTimeout(then, 0);
  };
  window.addEventListener('mouseup', released);
}
