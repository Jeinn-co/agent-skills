"""Canonical report resources; distributed by scripts/sync_shared.py."""
import json
import re
from pathlib import Path


class ReportI18n:
    def __init__(self, folder, storage_key):
        self.folder = Path(folder)
        self.storage_key = storage_key
        self.resources = {}
        for language, filename in (("en", "en.json"), ("zh", "zh-TW.json")):
            common = json.loads((self.folder / "locales/common" / filename).read_text(encoding="utf-8"))
            local = json.loads((self.folder / "locales" / filename).read_text(encoding="utf-8"))
            self.resources[language] = {**common, **local}
        # A native plugin update can replace this directory while the report server is running.
        self._assets = {
            name: (self.folder / "assets" / name).read_text(encoding="utf-8")
            for name in ("globe.svg", "report-toolbar.html", "i18next.min.js",
                         "report-language.js", "language-button.js")
        }

    def text(self, key, language="en", **values):
        """Values are already escaped when the destination is HTML."""
        message = self.resources[language].get(key, self.resources["en"].get(key))
        if message is None:
            raise KeyError("Unknown translation: " + key)
        return re.sub(r"\{\{(\w+)\}\}", lambda match: str(values[match[1]]), message)

    @staticmethod
    def pair(en, zh):
        """Render bilingual HTML data, such as personal role descriptions."""
        return '<span class="l-en">%s</span><span class="l-zh">%s</span>' % (en, zh)

    def bi(self, key, **values):
        return self.pair(self.text(key, "en", **values), self.text(key, "zh", **values))

    def template(self, page):
        return re.sub(r"@@i18n_([a-z0-9_]+)@@", lambda match: self.bi(match[1]), page)

    @property
    def language_button(self):
        return ('<button type="button" class="lang" id="lang" aria-label="%s">%s'
                '<span data-language-label>%s</span></button>'
                % (self.text("language_aria"), self.globe, self.text("language_target")))

    @property
    def globe(self):
        return self._assets["globe.svg"].strip()

    def toolbar(self, extra_buttons=""):
        markup = self._assets["report-toolbar.html"]
        markup = markup.replace("@@language_button@@", self.language_button).replace("@@extra_buttons@@", extra_buttons)
        return re.sub(r"@@(\w+)@@", lambda match: self.text(match[1]), markup)

    def with_toolbar(self, page, extra_buttons=""):
        button = self.language_button
        if button not in page:
            button = '<button type="button" class="lang" id="lang">%s</button>' % self.text("language_target")
        return page.replace(button, self.toolbar(extra_buttons), 1)

    def head(self):
        library = self._assets["i18next.min.js"]
        runtime = self._assets["report-language.js"]
        resources = {language: {"translation": messages} for language, messages in self.resources.items()}
        payload = json.dumps({"storageKey": self.storage_key, "resources": resources}, ensure_ascii=False).replace("<", "\\u003c")
        return library + "\n;window.reportLocale = " + payload + ";\n" + runtime

    def language_script(self):
        return self._assets["language-button.js"]
