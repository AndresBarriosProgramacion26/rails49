import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import { matteTokens } from './matte.js';

/**
 * Horizontal strip of image thumbnails for selecting and managing layout images.
 *
 * It also **shows which images are labeled complete**, which is the one thing
 * here that is not navigation: scanning a set for what is left to label is the
 * actual workflow (`SPEC.md` § Labeling completeness), and a state that had to
 * be read one image at a time would not serve it.
 *
 * The badge is a **readout and not the control**. The assertion is deliberate —
 * "a human asserts that no car in this image is unlabeled" — so it is made
 * through the editor's own checkbox for the image on screen, where the image is
 * large enough to check. A toggle sitting on a 64px thumbnail would let a click
 * aimed at selecting an image assert completeness by landing a few pixels off,
 * and this is the one flag in the format nothing else may set.
 *
 * The camera button takes the occupancy service's camera (#381), and is
 * disabled while the service sends no frame (`cameraDisabled`). The file button
 * adds images from files. `readOnly` drops the add and delete
 * controls, for a service that does not accept changes. `addable` false drops
 * the two add buttons alone, for the Review view (#458). `capturable` false
 * drops the camera button alone, for a corpus archive (#463).
 *
 * **Properties:** `images`, `complete`, `selectedIndex`, `cameraDisabled`,
 * `readOnly`, `addable`, `capturable`.
 *
 * @fires rr-image-select - When a thumbnail is clicked. Detail: { index: number }
 * @fires rr-image-delete - When the delete button on a thumbnail is clicked. Detail: { index: number }
 * @fires rr-image-add - When an add button is clicked. Detail: { source: 'camera' | 'file' }
 */
@customElement('rr-thumbnail-bar')
export class RRThumbnailBar extends LitElement {
  @property({ type: Array }) images: string[] = [];
  /**
   * `labeled_complete` per image, parallel to {@link images}.
   *
   * A separate array rather than a richer per-image object, because `images`
   * is a list of blob URLs the editor already builds and this element has no
   * business knowing what an `Image` record is. A short array reads as all
   * incomplete, which is the safe direction: the flag defaults to `false` and
   * nothing may claim it on a human's behalf.
   */
  @property({ type: Array }) complete: boolean[] = [];
  @property({ type: Number }) selectedIndex = -1;
  /** Whether the camera button is disabled. */
  @property({ attribute: false }) cameraDisabled = false;
  /** Whether to offer no add or delete. */
  @property({ attribute: false }) readOnly = false;
  /** Whether to offer the camera and file buttons. */
  @property({ attribute: false }) addable = true;
  /** Whether to offer the camera button. */
  @property({ attribute: false }) capturable = true;

  static styles = [
    lookTheme,
    matteTokens,
    css`
    :host {
      display: flex;
      align-items: center;
      height: 80px;
      padding: 0 1rem;
      gap: 1rem;
      background-color: var(--sl-color-neutral-100);
      border-bottom: 1px solid var(--sl-color-neutral-200);
      overflow-x: auto;
      user-select: none;
    }

    /* Hide scrollbar but allow scrolling */
    :host::-webkit-scrollbar {
      height: 4px;
    }
    :host::-webkit-scrollbar-thumb {
      background: var(--sl-color-neutral-300);
      border-radius: 2px;
    }

    .thumbnail-wrapper {
      position: relative;
      flex-shrink: 0;
      width: 64px;
      height: 64px;
    }

    img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      border: 2px solid transparent;
      border-radius: 4px;
      cursor: pointer;
      background: var(--photo-matte);
      transition: border-color 0.2s;
    }

    img.active {
      border-color: var(--sl-color-primary-500);
    }

    .delete-btn {
      position: absolute;
      top: -6px;
      right: -6px;
      width: 20px;
      height: 20px;
      background-color: var(--sl-color-danger-600);
      color: white;
      border-radius: 50%;
      display: none;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      font-size: 10px;
      box-shadow: 0 2px 4px rgba(0, 0, 0, 0.5);
      z-index: 10;
    }

    .thumbnail-wrapper:hover .delete-btn {
      display: flex;
    }

    /* Bottom-left, which is the one corner nothing else uses: the delete button
       is top-right and the active border runs the whole edge. Placed *inside*
       the frame where the delete button hangs outside it — a badge straddling
       the gap between two thumbnails reads as belonging to either one, and this
       one is persistent where the delete button appears only under the cursor
       that already says which thumbnail is meant. */
    .complete-badge {
      position: absolute;
      bottom: 3px;
      left: 3px;
      width: 18px;
      height: 18px;
      background-color: var(--sl-color-success-600);
      color: white;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
      box-shadow: 0 2px 4px rgba(0, 0, 0, 0.5);
      /* A readout, so it never eats the click that selects the image under it. */
      pointer-events: none;
      z-index: 5;
    }

    .add-btn {
      flex-shrink: 0;
      width: 64px;
      height: 64px;
      display: flex;
      align-items: center;
      justify-content: center;
      border: 2px dashed var(--sl-color-neutral-400);
      border-radius: 4px;
      color: var(--sl-color-neutral-500);
      cursor: pointer;
      font-size: 1.5rem;
      transition: all 0.2s;
    }

    .add-btn[aria-disabled='true'] {
      opacity: 0.5;
      cursor: default;
    }

    .add-btn:not([aria-disabled='true']):hover {
      border-color: var(--sl-color-primary-500);
      color: var(--sl-color-primary-500);
      background: var(--sl-color-neutral-200);
    }
  `,
  ];

  private _onSelect(index: number) {
    this.dispatchEvent(new CustomEvent('rr-image-select', {
      detail: { index },
      bubbles: true,
      composed: true
    }));
  }

  private _onDelete(e: Event, index: number) {
    e.stopPropagation();
    this.dispatchEvent(new CustomEvent('rr-image-delete', {
      detail: { index },
      bubbles: true,
      composed: true
    }));
  }

  private _onAdd(source: 'camera' | 'file') {
    if (source === 'camera' && this.cameraDisabled) return;
    this.dispatchEvent(new CustomEvent('rr-image-add', {
      detail: { source },
      bubbles: true,
      composed: true
    }));
  }

  render() {
    return html`
      ${this.images.map((url, index) => html`
        <div class="thumbnail-wrapper">
          <sl-tooltip content="Switch to image">
            <img 
              src="${url}" 
              class="${index === this.selectedIndex ? 'active' : ''}"
              @click=${() => this._onSelect(index)}
              alt="Thumbnail ${index + 1}"
            />
          </sl-tooltip>
          ${this.readOnly
            ? ''
            : html`<div class="delete-btn" @click=${(e: Event) => this._onDelete(e, index)}>
                <sl-icon name="x-lg"></sl-icon>
              </div>`}
          ${this.complete[index]
            ? html`<!-- role="img", because an aria-label on a role-less div is
                        not reliably exposed. No title: the badge takes no
                        pointer events, so a tooltip on it could never open. -->
              <div class="complete-badge" role="img" aria-label="Labeled complete">
                <sl-icon name="check-lg"></sl-icon>
              </div>`
            : ''}
        </div>
      `)}

      ${this.readOnly || !this.addable ? '' : this._renderAdd()}
    `;
  }

  private _renderAdd() {
    return html`
      ${this.capturable
        ? html`<sl-tooltip content="Capture from Camera">
            <div
              class="add-btn"
              aria-disabled=${this.cameraDisabled ? 'true' : 'false'}
              @click=${() => this._onAdd('camera')}
            >
              <sl-icon name="camera"></sl-icon>
            </div>
          </sl-tooltip>`
        : ''}

      <sl-tooltip content="Add Images from Files">
        <div class="add-btn" @click=${() => this._onAdd('file')}>
          <sl-icon name="folder-plus"></sl-icon>
        </div>
      </sl-tooltip>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-thumbnail-bar': RRThumbnailBar;
  }
}
