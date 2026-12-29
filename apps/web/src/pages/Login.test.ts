import { expect, test } from "vitest";
import { safeNext } from "./Login";

test.each([
  ["/app/v/abc?tab=summary", "/app/v/abc?tab=summary"], ["/app", "/app"],
  [null, "/app"], ["//evil.test", "/app"], ["https://evil.test/app", "/app"], ["/application", "/app"],
  ["/\\evil.test", "/app"], ["javascript:alert(1)", "/app"],
])("after signing in, %s leads to %s", (next, path) => {
  expect(safeNext(next)).toBe(path);
});
