import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import { chromium } from "@playwright/test"

test("pause shading covers the daily report row and its controls in light, dark and print", async () => {
  const stylesheet = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8")
  const rules = stylesheet.slice(stylesheet.indexOf(".task-pause-badge"), stylesheet.indexOf("@custom-variant"))
  const browser = await chromium.launch({ channel: "chrome", headless: true })
  try {
    const page = await browser.newPage()
    await page.setContent(`<style>${rules}</style>
      <table class="daily-report-table"><tbody>
        <tr id="paused">
          <td><span class="task-pause-badge" data-task-pause-badge>Pauzë</span><strong style="color: black">Title</strong></td>
          <td><select style="color: red; background: yellow"><option>In progress</option></select></td>
          <td><button style="color: blue; background: white">Edit</button></td>
        </tr>
        <tr id="active"><td><strong style="color: black">Other task</strong></td></tr>
      </tbody></table>
      <div class="swimlane-cell" id="paused-card">
        <span class="task-pause-badge" data-task-pause-badge>Pauzë</span>
        <strong style="color: black">Common View task</strong>
      </div>`)
    const colorOf = (selector) => page.locator(selector).evaluate((element) => getComputedStyle(element).color)
    const backgroundOf = (selector) => page.locator(selector).evaluate((element) => getComputedStyle(element).backgroundColor)
    for (const selector of ["#paused strong", "#paused select", "#paused button"]) {
      assert.equal(await colorOf(selector), "rgb(68, 81, 97)")
    }
    assert.equal(await backgroundOf("#paused select"), "rgb(203, 210, 218)")
    const badge = page.locator("#paused .task-pause-badge")
    assert.equal(await badge.evaluate((element) => getComputedStyle(element).fontSize), "13px")
    assert.equal(await colorOf("#paused .task-pause-badge"), "rgb(28, 40, 54)")
    assert.equal(await backgroundOf("#paused-card"), "rgb(203, 210, 218)")
    assert.equal(await colorOf("#paused-card .task-pause-badge"), "rgb(28, 40, 54)")
    assert.equal(await colorOf("#active strong"), "rgb(0, 0, 0)")

    await page.evaluate(() => document.documentElement.classList.add("dark"))
    assert.equal(await colorOf("#paused strong"), "rgb(224, 231, 240)")
    assert.equal(await backgroundOf("#paused td:first-child"), "rgb(72, 84, 101)")
    await page.emulateMedia({ media: "print" })
    assert.equal(await colorOf("#paused strong"), "rgb(68, 81, 97)")
    assert.equal(await backgroundOf("#paused td:first-child"), "rgb(203, 210, 218)")
  } finally {
    await browser.close()
  }
})
