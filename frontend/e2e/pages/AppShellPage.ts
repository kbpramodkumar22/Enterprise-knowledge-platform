import { expect, type Page } from "@playwright/test";

export type NavLabel =
  | "Home"
  | "Documents"
  | "Upload"
  | "Approvals"
  | "Knowledge Assistant"
  | "Audit Logs"
  | "Settings";

export class AppShellPage {
  readonly page: Page;

  constructor(page: Page) {
    this.page = page;
  }

  async goto() {
    await this.page.goto("/");
    await expect(this.page.locator(".topbar-title")).toBeVisible();
  }

  async navigateTo(label: NavLabel) {
    await this.page.locator(".spatial-dock button", { hasText: label }).click();
  }

  async selectPersona(nameSubstring: string) {
    const select = this.page.locator(".persona-select");
    const optionValue = await select
      .locator("option", { hasText: nameSubstring })
      .getAttribute("value");
    if (!optionValue) {
      throw new Error(`Persona option not found: ${nameSubstring}`);
    }
    await select.selectOption(optionValue);
  }
}
