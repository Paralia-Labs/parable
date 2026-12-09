/**
 * Custom element `<chip-toggle>`: a binary toggle button.
 *
 * Attributes: `data-key` (event identifier), `data-on` (initially active).
 * Fires bubbling `chip-toggle` with `detail: { key, on }` on user toggle.
 * `setOn(on)` sets the state without firing the event.
 */
class ChipToggle extends HTMLElement {
  connectedCallback() {
    if (this._initialized) return;
    this._initialized = true;

    this.setAttribute('role', 'button');
    this.setAttribute('tabindex', '0');
    this._on = this.hasAttribute('data-on');
    this.classList.toggle('on', this._on);

    this.addEventListener('click', () => this._toggle());
    this.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this._toggle(); }
    });
  }

  _toggle() {
    this._on = !this._on;
    this.classList.toggle('on', this._on);
    this.dispatchEvent(new CustomEvent('chip-toggle', {
      detail: { key: this.dataset.key, on: this._on },
      bubbles: true,
    }));
  }

  get on() { return this._on; }

  /**
   * Sets the state without firing `chip-toggle`.
   * @param {boolean} on - New state.
   */
  setOn(on) {
    this._on = !!on;
    this.classList.toggle('on', this._on);
  }
}

customElements.define('chip-toggle', ChipToggle);
