/**
 * Custom element `<app-header>` that renders a viewer's logo, title, and subtitle.
 *
 * Attributes: `app-title` (required), `app-subtitle`, `logo-src`.
 * Adds class `brand` to itself, so `app-chrome.css` brand styles apply.
 */
class AppHeader extends HTMLElement {
  connectedCallback() {
    if (this._initialized) return;
    this._initialized = true;

    this.classList.add('brand');
    this.textContent = '';

    const title    = this.getAttribute('app-title') || '';
    const subtitle = this.getAttribute('app-subtitle');
    const logoSrc  = this.getAttribute('logo-src');

    if (logoSrc) {
      const img = document.createElement('img');
      img.className = 'brand-logo';
      img.src = logoSrc;
      img.alt = '';
      this.appendChild(img);
    }

    const h1 = document.createElement('h1');
    h1.textContent = title;
    this.appendChild(h1);

    if (subtitle) {
      const tag = document.createElement('span');
      tag.className = 'tag';
      tag.textContent = subtitle;
      this.appendChild(tag);
    }
  }
}

customElements.define('app-header', AppHeader);
