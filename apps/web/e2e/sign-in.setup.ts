import { signIn, test } from "./base";

test("sign in once for all signed-in tests", async ({ page }) => {
  await signIn(page);
  await page.context().storageState({ path: "e2e/.data/session.json" });
});
