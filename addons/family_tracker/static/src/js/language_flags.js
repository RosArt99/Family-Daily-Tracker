/** @odoo-module **/

import { Component } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// The app's three languages; English is the one the code is written in.
const LANGUAGES = [
    { code: "en_US", flag: "/family_tracker/static/src/img/flags/gb.svg", label: "English" },
    { code: "ru_RU", flag: "/family_tracker/static/src/img/flags/rainbow.svg", label: "Русский" },
    { code: "uk_UA", flag: "/family_tracker/static/src/img/flags/ua.svg", label: "Українська" },
];

// Three flags on the Home page: tap one to switch your own language (saved on your user, so it
// follows you to every device), then the app reloads in it.
export class FamilyLanguageFlags extends Component {
    static template = "family_tracker.LanguageFlags";
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.user = useService("user");
        this.languages = LANGUAGES;
    }

    get current() {
        return (this.user.context && this.user.context.lang) || "en_US";
    }

    async choose(language) {
        if (language.code === this.current) {
            return;
        }
        await this.orm.write("res.users", [this.user.userId], { lang: language.code });
        browser.location.reload();
    }
}

registry.category("family_home_widgets").add("family_language_flags", FamilyLanguageFlags, { sequence: 1 });
