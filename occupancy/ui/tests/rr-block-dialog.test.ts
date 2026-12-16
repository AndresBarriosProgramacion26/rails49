import { describe, it, expect, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import type { SlInput } from '@shoelace-style/shoelace';
import '../src/rr-block-dialog.js';
import type { RRBlockDialog } from '../src/rr-block-dialog.js';

function nameField(el: RRBlockDialog): SlInput {
  return el.shadowRoot!.querySelector('#block-name')! as SlInput;
}

/** What the person reads under the field, or null when nothing is refused. */
function refusal(el: RRBlockDialog): string | null {
  return el.shadowRoot!.querySelector('.refusal')?.textContent?.trim() ?? null;
}

/** Types into the field the way a person does: a value and an `sl-input`. */
async function type(el: RRBlockDialog, text: string) {
  nameField(el).value = text;
  nameField(el).dispatchEvent(new CustomEvent('sl-input'));
  await el.updateComplete;
}

function confirm(el: RRBlockDialog) {
  (el.shadowRoot!.querySelector('#block-confirm') as HTMLElement).click();
}

describe('rr-block-dialog (#1897)', () => {
  let el: RRBlockDialog;
  let committed: unknown[];

  beforeEach(async () => {
    el = await fixture<RRBlockDialog>(html`<rr-block-dialog></rr-block-dialog>`);
    committed = [];
    el.addEventListener('rr-block-commit', e => committed.push((e as CustomEvent).detail));
  });

  it('opens on the name offered, or a blank field for none', async () => {
    await el.show('c3', { taken: [] });
    expect(nameField(el).value).toBe('c3');
    await el.show(null, { taken: [] });
    expect(nameField(el).value).toBe('');
  });

  it('commits the name, trimmed', async () => {
    await el.show(null, { taken: [] });
    await type(el, '  c3  ');
    confirm(el);
    expect(committed).toEqual([{ name: 'c3' }]);
  });

  it('commits on Enter', async () => {
    await el.show('c3', { taken: [] });
    nameField(el).dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, composed: true }));
    expect(committed).toEqual([{ name: 'c3' }]);
  });

  it('refuses a blank name, a bad character and a name whose sensor ids are taken, and commits nothing', async () => {
    await el.show(null, { taken: ['c3.B'] });
    for (const text of ['', 'c/3', 'c3']) {
      await type(el, text);
      expect(refusal(el), text).not.toBeNull();
      confirm(el);
      await el.updateComplete;
    }
    expect(committed).toEqual([]);
    expect(refusal(el)).toBe('Another sensor in this layout already has the id c3.B.');
  });

  it('clears a refusal left over from the last time it was open', async () => {
    await el.show(null, { taken: [] });
    await type(el, 'c/3');
    await el.show('c3', { taken: [] });
    expect(refusal(el)).toBeNull();
  });
});
