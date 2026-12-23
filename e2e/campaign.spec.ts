import { expect, type Page, test } from "@playwright/test";

/** Anything the browser logs as an error fails the test. */
function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    // "Am I signed in?" is answered with a 401 when the demo opens, and browsers log that
    if (message.type() === "error" && !message.text().includes("401")) errors.push(message.text());
  });
  return errors;
}

const shot = (page: Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: `${process.env.SCREENSHOTS}/${name}.png` }) : undefined;

test("from an Excel file to answered replies, in the demo", async ({ page }) => {
  const errors = watchForErrors(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).first().click();

  await page.getByRole("button", { name: "Use a sample file" }).click();
  await expect(page.getByText("sample-leads.xlsx")).toBeVisible();
  await shot(page, "1-upload");
  await page.getByRole("button", { name: "Start working" }).click();

  // The agent reads, cleans and writes on its own, then stops for approval
  await expect(page.getByRole("heading", { name: "Ready to write to 11 people" })).toBeVisible();
  await expect(page.getByText("Left out: 1 without a valid email, 1 repeated.")).toBeVisible();
  await expect(page.getByRole("radio", { name: /Send for real/ })).toBeDisabled();
  await shot(page, "2-approval");

  // Read one email and change it
  await page.getByRole("listitem").getByRole("button", { name: /^Priya Nair/ }).click();
  const panel = page.getByRole("dialog");
  await expect(panel.getByText("How we met: Asked about ticket routing at a meetup")).toBeVisible();
  await panel.getByRole("button", { name: "Edit" }).first().click();
  await panel.getByLabel("Subject").fill("Ticket routing at Kitebase");
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByText("Changed by you")).toBeVisible();
  await page.waitForTimeout(300);
  await shot(page, "3-email");
  await panel.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "Start the practice run" }).click();
  await expect(page.getByText("People contacted")).toBeVisible();
  await expect(page.getByText("Practice run finished")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/^Sent email 1 to Priya Nair: “Ticket routing at Kitebase”/)).toBeVisible();
  await shot(page, "4-results");

  // A reply the agent was not sure about is answered by a person
  await page.getByRole("link", { name: "Open inbox" }).click();
  await page.getByRole("button", { name: /Asked a question/ }).click();
  await expect(page.getByText("I need you on this one")).toBeVisible();
  await page.getByLabel("I need you on this one").fill("It is 20 dollars a month, and setup takes a day.");
  await shot(page, "5-inbox");
  await page.getByRole("button", { name: "Send answer" }).click();
  await expect(page.getByRole("article").filter({ hasText: "It is 20 dollars a month" })).toContainText("Your answer");

  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await expect(page.getByText("chloe@maisonpli.example.com")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the workflow on the canvas is the one that runs", async ({ page }) => {
  const errors = watchForErrors(page);
  await page.goto("/login");
  await page.getByRole("button", { name: "try the demo" }).click();
  await page.getByRole("button", { name: "Use a sample file" }).click();
  await page.getByRole("button", { name: "Start working" }).click();
  await expect(page.getByRole("heading", { name: "Ready to write to 11 people" })).toBeVisible();
  const map = page.getByRole("region", { name: "Workflow" });
  await expect(map.getByRole("button", { name: /Did they open it/ })).toBeVisible();
  await map.scrollIntoViewIfNeeded();
  await shot(page, "8-workflow");

  // Founders get a call instead: a question on the first arrow, which hands them to a person
  await map.getByRole("button", { name: "Add a step here" }).first().click();
  await page.getByRole("menuitem", { name: "Question" }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel("What should I ask?").selectOption({ label: "Do their details mention certain words?" });
  await panel.getByLabel("Words, separated by commas").fill("founder, co-founder");
  await panel.getByLabel("If yes").selectOption({ label: "Finish" });
  await panel.getByLabel("If no").selectOption({ label: "Email: Introduce yourself and ask one easy question" });
  await shot(page, "9-step");
  await panel.getByRole("button", { name: "Done" }).click();
  await map.getByRole("button", { name: "Add a step here" }).nth(1).click();
  await page.getByRole("menuitem", { name: "Hand to a person" }).click();
  await panel.getByLabel("What should happen now?").fill("Call them");
  await panel.getByRole("button", { name: "Done" }).click();
  await map.getByRole("button", { name: "Save workflow" }).click();
  await expect(page.getByText(/You changed the workflow/).last()).toBeVisible();
  await expect(map.getByRole("button", { name: "Save workflow" })).toBeHidden();

  await page.getByRole("button", { name: "Start the practice run" }).click();
  await expect(page.getByText(/^Your turn with .*: Call them$/).first()).toBeVisible();
  await page.waitForTimeout(1500);
  await shot(page, "10-running");

  // Change it halfway: everyone carries on in the new workflow
  await map.getByRole("button", { name: "Pause and edit" }).click();
  await map.getByRole("button", { name: /Say goodbye politely/ }).click();
  await panel.getByLabel("What should this email do?").fill("Offer a free trial");
  await panel.getByRole("button", { name: "Done" }).click();
  await map.getByRole("button", { name: "Save workflow" }).click();
  await expect(page.getByText(/I am writing new emails for \d+ leads?\.$/)).toBeVisible();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("Practice run finished")).toBeVisible({ timeout: 60_000 });
  await expect(map.getByRole("button", { name: /Offer a free trial/ })).toContainText(/[1-9]\d* sent/);
  await shot(page, "11-finished");
  expect(errors).toEqual([]);
});

test("on autopilot nobody has to click anything after the upload", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "try the demo" }).click();
  await page.getByRole("button", { name: "Use a sample file" }).click();
  await expect(page.getByRole("radio", { name: /Ask me first/ })).toBeChecked();
  await expect(page.getByRole("radio", { name: /Autopilot, send for real/ })).toBeDisabled();
  await page.getByRole("radio", { name: /Autopilot, practice run/ }).check();
  await shot(page, "7-autopilot");
  await page.getByRole("button", { name: "Start working" }).click();
  await expect(page.getByText("Practice run finished")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/Autopilot is on. Starting with 11 leads/)).toBeVisible();
});

test("a new customer signs up, and sending for real asks for what is missing", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Your name").fill("Meera Rao");
  await page.getByLabel("Company").fill("Kite & Co");
  await page.getByLabel("Work email").fill(`meera-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();

  await page.getByLabel("Spreadsheet of leads").setInputFiles({
    name: "October list.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Contact,E-mail\nAda Bell,ada@bell.example.com\n"),
  });
  await page.getByLabel("What do you offer").fill("We print business cards the same day. One email only.");
  await page.getByRole("button", { name: "Start working" }).click();
  await expect(page.getByRole("heading", { name: "October list" })).toBeVisible();
  await page.getByRole("radio", { name: /Send for real/ }).check();
  await expect(page.getByText(/To send for real I still need/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve and send" })).toBeDisabled();

  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByLabel("Postal address").fill("1 Hill Road, Pune");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Postal address")).toHaveValue("1 Hill Road, Pune");
  await shot(page, "6-settings");

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Try the demo" }).first()).toBeVisible();
  await page.goto("/leads");
  await expect(page).toHaveURL(/\/login\?next=/);
});

test("a file without email addresses is explained", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "try the demo" }).click();
  await page.getByLabel("Spreadsheet of leads").setInputFiles({
    name: "cities.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Name,City\nAda,Pune\n"),
  });
  await page.getByLabel("What do you offer").fill("We print business cards");
  await page.getByRole("button", { name: "Start working" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "I could not find a column with email addresses" })).toBeVisible();
});

test("every page fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).first().click();
  await page.getByRole("button", { name: "Use a sample file" }).click();
  await page.getByRole("button", { name: "Start working" }).click();
  await expect(page.getByRole("heading", { name: /Ready to write to/ })).toBeVisible();
  const campaign = new URL(page.url()).pathname;
  for (const path of ["/", "/campaigns", campaign, "/inbox", "/leads", "/settings", "/login", "/signup"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await shot(page, `phone${path.replaceAll("/", "-")}`);
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, `${path} scrolls sideways`).toBeLessThanOrEqual(375);
  }
});
