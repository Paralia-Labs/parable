/**
 * Custom element `<theme-toggle>`: switches the `light` class on `<body>`.
 *
 * Attributes: `default-theme` ("dark" or "light", used when nothing is stored),
 * `storage-key` (localStorage key, default "paralia-theme", shared by all apps).
 * Fires bubbling `theme-change` with `detail: { theme }` on connect and on toggle.
 */
class ThemeToggle extends HTMLElement {
  connectedCallback() {
    if (this._initialized) return;
    this._initialized = true;

    this.classList.add('theme-toggle');
    this.setAttribute('role', 'button');
    this.setAttribute('tabindex', '0');

    this._storageKey = this.getAttribute('storage-key') || 'paralia-theme';
    const fallback = this.getAttribute('default-theme') === 'light' ? 'light' : 'dark';
    this._theme = localStorage.getItem(this._storageKey) || fallback;

    this._render();

    this.addEventListener('click', () => this._toggle());
    this.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this._toggle(); }
    });
  }

  _toggle() {
    this._theme = this._theme === 'dark' ? 'light' : 'dark';
    localStorage.setItem(this._storageKey, this._theme);
    this._render();
  }

  _render() {
    document.body.classList.toggle('light', this._theme === 'light');
    this.textContent = this._theme === 'dark' ? '◑ dark' : '◑ light';
    this.dispatchEvent(new CustomEvent('theme-change', {
      detail: { theme: this._theme },
      bubbles: true,
    }));
  }

  get theme() { return this._theme; }
}

customElements.define('theme-toggle', ThemeToggle);
