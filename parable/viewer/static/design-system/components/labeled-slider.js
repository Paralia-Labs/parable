/**
 * Custom element `<labeled-slider>`: a range input with a label and live value.
 *
 * Attributes: `name`, `label`, `min`, `max`, `step`, `value`, `decimals`.
 * Fires bubbling `labeled-slider-input` while dragging and `labeled-slider-change`
 * on release, both with `detail: { name, value }`.
 * `configure({ min, max, step, value })` updates the range without firing events.
 */
class LabeledSlider extends HTMLElement {
  connectedCallback() {
    if (this._initialized) return;
    this._initialized = true;

    const name     = this.getAttribute('name')     ?? '';
    const label    = this.getAttribute('label')    ?? '';
    const min      = this.getAttribute('min')      ?? '0';
    const max      = this.getAttribute('max')      ?? '100';
    const step     = this.getAttribute('step')     ?? '1';
    const value    = this.getAttribute('value')    ?? '50';
    this._decimals = parseInt(this.getAttribute('decimals') ?? '0', 10);

    this.innerHTML = `
      <div class="ls-row">
        <span class="ls-label">${label}</span>
        <span class="ls-value">${this._format(value)}</span>
      </div>
      <input type="range" min="${min}" max="${max}" step="${step}" value="${value}">
    `;

    this._input   = this.querySelector('input');
    this._display = this.querySelector('.ls-value');

    this._input.addEventListener('input', () => {
      this._display.textContent = this._format(this._input.value);
      this.dispatchEvent(new CustomEvent('labeled-slider-input', {
        detail: { name, value: +this._input.value },
        bubbles: true,
      }));
    });

    this._input.addEventListener('change', () => {
      this.dispatchEvent(new CustomEvent('labeled-slider-change', {
        detail: { name, value: +this._input.value },
        bubbles: true,
      }));
    });
  }

  _format(v) { return this._decimals > 0 ? (+v).toFixed(this._decimals) : v; }

  get value() { return +this._input.value; }

  /**
   * Updates the range without firing events. Omitted keys are unchanged.
   * @param {{min?: number, max?: number, step?: number, value?: number}} range - New range values.
   */
  configure({ min, max, step, value } = {}) {
    if (!this._input) return;
    if (min   !== undefined) this._input.min   = min;
    if (max   !== undefined) this._input.max   = max;
    if (step  !== undefined) this._input.step  = step;
    if (value !== undefined) {
      this._input.value = value;
      this._display.textContent = this._format(value);
    }
  }
}

customElements.define('labeled-slider', LabeledSlider);
