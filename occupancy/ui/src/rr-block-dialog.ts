import { LitElement, html, css } from 'lit';
import { customElement, query, state } from 'lit/decorators.js';
import { lookTheme, type LookDialog } from '@rails49/look';
import '@shoelace-style/shoelace/dist/components/input/input.js';
import '@shoelace-style/shoelace/dist/components/button/button.js';
import type { SlInput } from '@shoelace-style/shoelace';
import { blockName, blockNameRefusal } from './block.js';

/** What a committed dialog reports: the block's name, trimmed, which the rule accepts. */
export interface BlockCommitDetail {
  readonly name: string;
}

/**
 * Asks for a block's name (#1897), as `rr-sensor-dialog` asks for a sensor's
 * id. The block's sensors are `<name>.A` and `<name>.B`, so the name is
 * judged by `blockNameRefusal`, and a refusal shows under the field as the
 * person types. Save and Enter do nothing until it is fixed.
 *
 * **Properties:** none. Opened with {@link show}.
 *
 * @fires rr-block-commit - The user confirmed a name the rule accepts. Detail: {@link BlockCommitDetail}
 */
@customElement('rr-block-dialog')
export class RRBlockDialog extends LitElement {
  /** Why the typed name is refused, shown under the field, or null when it is not. */
  @state() private _refusal: string | null = null;
  /** Every sensor id in the layout but the block's own ends. */
  private _taken: readonly string[] = [];

  @query('look-dialog') private _dialog!: LookDialog;
  @query('#block-name') private _nameField!: SlInput;

  static styles = [
    lookTheme,
    css`
    .hint {
      color: var(--sl-color-neutral-500);
      font-size: var(--sl-font-size-small);
      margin-bottom: 1rem;
    }

    #block-name::part(input) {
      font-family: var(--sl-font-mono);
    }

    .refusal {
      color: var(--sl-color-danger-600);
      font-size: var(--sl-font-size-small);
      margin-top: 0.25rem;
    }
  `,
  ];

  /**
   * Opens the dialog on `name`, or a blank field for null.
   *
   * @param options.taken Every sensor id in the layout but the block's own ends.
   */
  public async show(name: string | null, options: { taken: readonly string[] }): Promise<void> {
    this._taken = options.taken;
    this._refusal = null;
    await this.updateComplete;
    this._nameField.value = name ?? '';
    void this._dialog.show();
    this._nameField.focus();
  }

  public hide(): void {
    this._dialog?.hide();
  }

  private _judge(): string | null {
    return blockNameRefusal(this._nameField.value, this._taken);
  }

  private _onInput() {
    this._refusal = this._judge();
  }

  private _onConfirm() {
    this._refusal = this._judge();
    if (this._refusal !== null) return;
    const name = blockName(this._nameField.value);
    this.hide();
    this.dispatchEvent(
      new CustomEvent<BlockCommitDetail>('rr-block-commit', { detail: { name }, bubbles: true, composed: true })
    );
  }

  private _onKeyDown(event: KeyboardEvent) {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    this._onConfirm();
  }

  render() {
    return html`
      <look-dialog label="Block" size="small">
        <div class="hint">
          The block's sensors are named after it: the name with .A at its first end and .B at its
          second. Give it the name the block has in control's layout.
        </div>

        <div @keydown=${this._onKeyDown}>
          <sl-input
            id="block-name"
            label="Name"
            type="text"
            placeholder="e.g. c3"
            @sl-input=${this._onInput}
          ></sl-input>
          ${this._refusal ? html`<div class="refusal" role="alert">${this._refusal}</div>` : ''}
        </div>

        <sl-button id="block-cancel" slot="footer" @click=${() => this.hide()}>Cancel</sl-button>
        <sl-button id="block-confirm" slot="footer" variant="primary" @click=${this._onConfirm}>
          Save
        </sl-button>
      </look-dialog>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-block-dialog': RRBlockDialog;
  }

  interface HTMLElementEventMap {
    'rr-block-commit': CustomEvent<BlockCommitDetail>;
  }
}
