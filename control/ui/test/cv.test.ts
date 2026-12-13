/**
 * A CV request as the page makes it and its answer as the page reads it
 * (#1614, BUS.md `cv_wanted` and `cv_answered`): the answer read, the fields
 * checked, the request's id and the words shown. No DOM.
 */

import { describe, expect, it } from "vitest";

import {
  answered,
  asking,
  cvAnswer,
  cvId,
  wholeIn,
  type CvAnswer,
  type CvRequest,
} from "../src/model/cv.js";

describe("cvAnswer", () => {
  const said = (fields: Record<string, unknown>) => ({ event: "cv_answered", ...fields });

  it("reads an answer with a value", () => {
    expect(cvAnswer(said({ id: "k3x9-1", cv: 8, value: 151 }))).toEqual({
      id: "k3x9-1",
      cv: 8,
      value: 151,
      failed: null,
    });
  });

  it("reads a failed answer", () => {
    expect(cvAnswer(said({ id: "k3x9-2", cv: 5, failed: "track power is not on" }))).toEqual({
      id: "k3x9-2",
      cv: 5,
      value: null,
      failed: "track power is not on",
    });
  });

  it("reads a failed answer with no CV", () => {
    expect(cvAnswer(said({ id: "k3x9-3", failed: "the request could not be read" }))).toEqual({
      id: "k3x9-3",
      cv: null,
      value: null,
      failed: "the request could not be read",
    });
  });

  it.each([
    ["no id", { cv: 8, value: 151 }],
    ["an empty id", { id: "", cv: 8, value: 151 }],
    ["an id that is a number", { id: 7, cv: 8, value: 151 }],
    ["a value and a failure", { id: "a", cv: 8, value: 151, failed: "no" }],
    ["neither a value nor a failure", { id: "a", cv: 8 }],
    ["a value with no CV", { id: "a", value: 151 }],
    ["CV 0", { id: "a", cv: 0, value: 1 }],
    ["CV 1025", { id: "a", cv: 1025, value: 1 }],
    ["CV true", { id: "a", cv: true, value: 1 }],
    ["CV null", { id: "a", cv: null, failed: "no" }],
    ["value -1", { id: "a", cv: 8, value: -1 }],
    ["value 256", { id: "a", cv: 8, value: 256 }],
    ["value true", { id: "a", cv: 8, value: true }],
    ["value 3.5", { id: "a", cv: 8, value: 3.5 }],
    ["value null", { id: "a", cv: 8, value: null }],
    ["an empty failure", { id: "a", cv: 8, failed: "" }],
    ["a failure that is a number", { id: "a", cv: 8, failed: 7 }],
    ["failure null", { id: "a", cv: 8, failed: null }],
  ])("reads an answer with %s as none", (_, fields) => {
    expect(cvAnswer(said(fields))).toBeNull();
  });
});

describe("wholeIn", () => {
  it("reads a whole number within the range", () => {
    expect(wholeIn("8", 1, 1024)).toBe(8);
    expect(wholeIn(" 1024 ", 1, 1024)).toBe(1024);
    expect(wholeIn("0", 0, 255)).toBe(0);
  });

  it.each(["0", "1025", "", "-1", "5.5", "5.0", "1e3", "0x10"])(
    "reads %j against 1 to 1024 as none",
    (text) => {
      expect(wholeIn(text, 1, 1024)).toBeNull();
    },
  );
});

describe("cvId", () => {
  it("keeps the page's prefix and counts its requests", () => {
    const first = cvId();
    const second = cvId();
    const form = /^([0-9a-f]{8})-([1-9][0-9]*)$/;
    const [, prefix1, count1] = form.exec(first)!;
    const [, prefix2, count2] = form.exec(second)!;
    expect(prefix2).toBe(prefix1);
    expect(Number(count2)).toBe(Number(count1) + 1);
  });
});

describe("the words", () => {
  const READ: CvRequest = { id: "a", track: "programming", cv: 8 };
  const WRITE: CvRequest = { id: "b", track: "programming", cv: 5, value: 84 };
  const SEND: CvRequest = { id: "c", track: "main", addr: "460", cv: 5, value: 84 };

  const value = (id: string, cv: number, n: number): CvAnswer => ({
    id,
    cv,
    value: n,
    failed: null,
  });
  const failed = (id: string, cv: number): CvAnswer => ({
    id,
    cv,
    value: null,
    failed: "track power is not on",
  });

  it("say what a request waits for", () => {
    expect(asking(READ)).toBe("Reading CV 8 on the programming track…");
    expect(asking(WRITE)).toBe("Writing 84 to CV 5 on the programming track…");
    expect(asking(SEND)).toBe("Sending 84 to CV 5 at address 460…");
  });

  it("say what an answer with a value means", () => {
    expect(answered(READ, value("a", 8, 151))).toBe("CV 8 is 151.");
    expect(answered(WRITE, value("b", 5, 84))).toBe(
      "CV 5 is 84. The decoder confirmed the write.",
    );
    expect(answered(SEND, value("c", 5, 84))).toBe(
      "Sent 84 to CV 5 at address 460. A decoder on the main does not confirm a write.",
    );
  });

  it("say why a request failed", () => {
    expect(answered(READ, failed("a", 8))).toBe("Reading CV 8 failed: track power is not on");
    expect(answered(WRITE, failed("b", 5))).toBe(
      "Writing 84 to CV 5 failed: track power is not on",
    );
    expect(answered(SEND, failed("c", 5))).toBe(
      "Writing 84 to CV 5 failed: track power is not on",
    );
  });

  it("say a request had no answer within the limit", () => {
    expect(answered(READ, null)).toBe("Reading CV 8 failed: no answer within 15 s");
    expect(answered(WRITE, null)).toBe("Writing 84 to CV 5 failed: no answer within 15 s");
    expect(answered(SEND, null)).toBe("Writing 84 to CV 5 failed: no answer within 15 s");
  });
});
