import { expect, test } from "vitest";
import { shown } from "./modules";

test("this device's choice wins over the account's, and everything shows by default", () => {
  expect(shown(null)).toEqual({ car: true, pace: true, files: true });
  expect(shown(null, { car: false })).toEqual({ car: false, pace: true, files: true });
  expect(shown('{"car":true,"files":false}', { car: false, pace: false })).toEqual({ car: true, pace: false, files: false });
  expect(shown("not json", { pace: false })).toEqual({ car: true, pace: false, files: true });
  expect(shown("null")).toEqual({ car: true, pace: true, files: true });
});
