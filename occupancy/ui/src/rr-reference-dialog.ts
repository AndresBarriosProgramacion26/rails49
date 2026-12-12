import { LitElement, html, css } from 'lit';
import { customElement, query, state } from 'lit/decorators.js';
import { lookTheme, type LookDialog } from '@rails49/look';
import '@shoelace-style/shoelace/dist/components/button/button.js';

/** What the dialog says about the images a new reference image deletes. */
function countText(count: number): string {
  if (count === 0) return 'No image on the box is in the old pose, so none is deleted.';
  if (count === 1) return '1 image on the box is in the old pose. It is deleted, and cannot be brought back.';
  return `${count} images on the box are in the old pose. They are deleted, and cannot be brought back.`;
}

/**
 * Asks before Setup takes a new reference image (#461): says how many images on
 * the box are in the old pose and go with it.
 *
 * **Properties:** none. It is opened with {@link show} and the count.
 *
 * @fires rr-reference-confirm - The person confirmed. No detail. Cancel fires nothing.
 */
@customElement('rr-reference-dialog')
export class RRReferenceDialog extends LitElement {
  /** How many images under `images/` the new reference image deletes. */
  @state() private _count = 0;

  @query('look-dialog') private _dialog!: LookDialog;

  static styles = [
    lookTheme,
    css`
      .hint {
        color: var(--sl-color-neutral-600);
        margin-bottom: 1rem;
      }
    `,
  ];

  /** Opens the dialog on `count` images to delete. */
  public async show(count: number): Promise<void> {
    this._count = count;
    await this.updateComplete;
    void this._dialog.show();
  }

  public hide(): void {
    this._dialog?.hide();
  }

  private _onConfirm() {
    this.hide();
    this.dispatchEvent(new CustomEvent('rr-reference-confirm', { bubbles: true, composed: true }));
  }

  render() {
    return html`
      <look-dialog label="New reference image" size="small">
        <div class="hint">
          The camera's next picture becomes the reference image, under a new archive. The layout stays
          as it is, for you to redraw on the new image.
        </div>
        <div class="count">${countText(this._count)}</div>

        <sl-button id="reference-cancel" slot="footer" @click=${() => this.hide()}>Cancel</sl-button>
        <sl-button id="reference-confirm" slot="footer" variant="primary" @click=${this._onConfirm}>
          Take new reference image
        </sl-button>
      </look-dialog>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-reference-dialog': RRReferenceDialog;
  }

  interface HTMLElementEventMap {
    'rr-reference-confirm': CustomEvent<void>;
  }
}
