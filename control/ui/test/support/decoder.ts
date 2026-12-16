/**
 * A locomotive's decoder section mounted alone (#1777): `tc-decoder` handed
 * one decoder's status, as the stock view hands it `DecoderSnapshot.of`, with
 * the store behind `fetch` that `serving` put there.
 *
 * Tests only, and it defines no element: a suite's own
 * `import "../src/ui/tc-decoder.js"` is what registers `tc-decoder`.
 */

import { NO_DECODERS, type DecoderStatus } from "../../src/model/decoders.js";
import type { Scale } from "../../src/model/settings.js";
import type { TcDecoder } from "../../src/ui/tc-decoder.js";
import { settled } from "./shell.js";

/** The status of a decoder nothing has been said of. */
export const NOTHING: DecoderStatus = NO_DECODERS.of("460");

/** What the stock view hands the section beside the status. */
export interface Car {
  maxSpeed?: number;
  scale?: Scale | null;
}

/** The section for `addr`, handed `status` over `NOTHING`, mounted, and the
 *  record read. */
export async function mountedDecoder(
  addr: string,
  status: Partial<DecoderStatus> = {},
  car: Car = {},
): Promise<TcDecoder> {
  const decoder = document.createElement("tc-decoder");
  decoder.addr = addr;
  decoder.status = { ...NOTHING, ...status };
  if (car.maxSpeed !== undefined) decoder.maxSpeed = car.maxSpeed;
  if (car.scale !== undefined) decoder.scale = car.scale;
  document.body.append(decoder);
  await settled(decoder);
  return decoder;
}

/** The next status handed down: the one held with `status` over it. */
export async function handed(decoder: TcDecoder, status: Partial<DecoderStatus>): Promise<void> {
  decoder.status = { ...decoder.status, ...status };
  await settled(decoder);
}

/** Another car's address handed down, with `status` over `NOTHING`. */
export async function readdressed(
  decoder: TcDecoder,
  addr: string,
  status: Partial<DecoderStatus> = {},
): Promise<void> {
  decoder.addr = addr;
  decoder.status = { ...NOTHING, ...status };
  await settled(decoder);
}
