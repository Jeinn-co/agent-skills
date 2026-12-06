---
name: verify-pdf
description: Verify a web UI against a ticket, spec, or change and create a PDF with measured results and annotated screenshots. Use when the user requests a browser-based acceptance or verification report as a PDF.
license: MIT
metadata:
  author: Jeinn
  version: "1.0.0"
---

# Verify a web UI and export a PDF

Use the browser and authentication workflow approved for the workspace. Live verification needs access to the target page, a browser automation tool, and a PDF exporter and viewer. Use an existing signed-in session when the workspace permits it. If access or tooling is missing, identify the affected checks and report them as unverified.

## Define the checks

1. Read the requested ticket, spec, or diff and identify what the user wants proved. Give each check a number and record the route, viewport, state, and expected result.
2. Confirm the environment and data source. Distinguish a live API from mock or fixture data, and record the branch and commit or local diff when relevant.

## Collect browser evidence

1. Open each requested route and reach the specified state using the approved browser. Measure what matters to the check, such as overflow, element count, position, or link target. Record the observed result beside its expected result. Capture a screenshot that includes the relevant area at the requested viewport.
2. Add a readable numbered callout for each screenshot finding. Use a temporary DOM overlay or annotate the captured image. Keep measurements independent of the overlay. Remove any temporary overlay afterward, and keep edits out of application source.
3. Exclude secrets and sensitive data from the report and its screenshots. Use disposable test data for interactions that write data. If a check requires a production write, a deployment, or an account change, get permission for that action or report the check as unverified.

## Assemble and export

1. Build a local, printable HTML report with the verification scope, environment, data source, viewports, and a checklist of expected versus observed results. Use **Pass**, **Fail**, or **Unverified** with a reason for each result. Match each screenshot's callout number to its checklist item. Escape page-derived text in the HTML and use local evidence images.
2. Use the user's requested paper size and orientation. When unspecified, A4 is a starting point. Choose another size or landscape if the evidence reads better. Let content flow across as many pages as needed. Use print CSS and page breaks to keep captions with their screenshots. Preserve legible text and the full evidence for each check.
3. Export using the approved PDF tool. With Playwright CLI, open the local report and use `playwright-cli pdf --filename=<output.pdf>`. When precise paper sizing or printed backgrounds are needed, use an approved renderer that honors the report's print settings. Playwright's `page.pdf()` supports `preferCSSPageSize: true` and `printBackground: true`.
4. Save the PDF to the user's requested location, or `docs/<scope>-verification.pdf` in the workspace by default. Keep intermediate HTML and screenshots in the workspace's scratch or artifact location. When finished, close browser sessions and stop temporary servers only if you started them for this report.

## Inspect the exported PDF

Render or open every page. Check that tables are readable, evidence and captions are intact, callouts match the checklist, and page breaks leave the content visible. Fix the layout and re-export when needed. If any page cannot be visually inspected, report the limitation.

Return a link to the PDF, the pass/fail/unverified counts, and the actual environment and data source. Keep delivery local unless the user requests sharing or publication.
