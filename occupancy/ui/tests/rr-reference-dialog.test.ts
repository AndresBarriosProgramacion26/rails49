import { describe, it, expect, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-reference-dialog.js';
import type { RRReferenceDialog } from '../src/rr-reference-dialog.js';

const press = (el: RRReferenceDialog, id: string) =>
  (el.shadowRoot!.querySelector(`#${id}`) as HTMLElement).click();

const text = (el: RRReferenceDialog) => el.shadowRoot!.querySelector('.count')!.textContent!.replace(/\s+/g, ' ').trim();

describe('rr-reference-dialog', () => {
  let el: RRReferenceDialog;
  let confirmed: number;

  beforeEach(async () => {
    el = await fixture<RRReferenceDialog>(html`<rr-reference-dialog></rr-reference-dialog>`);
    confirmed = 0;
    el.addEventListener('rr-reference-confirm', () => confirmed++);
  });

  it('names three images when three images are under images/', async () => {
    await el.show(3);
    expect(text(el)).toBe('3 images on the box are in the old pose. They are deleted, and cannot be brought back.');
  });

  it('names one image in the singular', async () => {
    await el.show(1);
    expect(text(el)).toBe('1 image on the box is in the old pose. It is deleted, and cannot be brought back.');
  });

  it('says no image is deleted when there is none', async () => {
    await el.show(0);
    expect(text(el)).toBe('No image on the box is in the old pose, so none is deleted.');
  });

  it('fires rr-reference-confirm on confirm', async () => {
    await el.show(3);
    press(el, 'reference-confirm');
    expect(confirmed).toBe(1);
  });

  it('fires nothing on cancel', async () => {
    await el.show(3);
    press(el, 'reference-cancel');
    expect(confirmed).toBe(0);
  });
});
