/** @odoo-module **/

import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { FamilyPushCard } from "./push_card";
import { _t } from "@web/core/l10n/translation";

const MODEL = "family.ai.chat";
// Anything can open the chat with
// env.bus.trigger(OPEN_CHAT_EVENT).
export const OPEN_CHAT_EVENT = "FAMILY_AI:OPEN_CHAT";

const EXAMPLES = [
    _t("What sweets do we have?"),
    _t("How much protein is left for me today?"),
    _t("How many times was I at the gym this month?"),
    _t("How much did we spend on restaurants this month?"),
    _t("What high-protein dinner can I make?"),
];

// The chat itself: a sheet over the lower part of the screen.
export class FamilyChatPanel extends Component {
    static template = "family_ai.ChatPanel";
    static components = { FamilyPushCard };
    static props = { close: Function, onChanged: Function };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.listRef = useRef("list");
        this.inputRef = useRef("input");
        this.panelRef = useRef("panel");
        this.examples = EXAMPLES;
        this.state = useState({ messages: [], text: "", sending: false, configured: true, loaded: false, showPush: false });
        onWillStart(async () => {
            const data = await this.orm.call(MODEL, "get_chat", []);
            this.state.messages = data.messages;
            this.state.configured = data.configured;
            this.state.loaded = true;
        });
        onMounted(() => {
            this.scrollDown();
            this.followKeyboard();
        });
        onPatched(() => this.scrollDown());
        onWillUnmount(() => this.stopFollowingKeyboard());
    }

    // iOS keeps fixed elements at the bottom of the *layout* viewport, i.e. behind the keyboard.
    // Lift the sheet by the keyboard's height (and cap it to what is visible) while it is open.
    followKeyboard() {
        const vv = window.visualViewport;
        if (!vv) {
            return;
        }
        this.onViewport = () => {
            const el = this.panelRef.el;
            if (!el) {
                return;
            }
            const keyboard = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
            el.style.setProperty("--fam-ai-keyboard", `${keyboard}px`);
            el.style.setProperty("--fam-ai-visible", `${vv.height}px`);
            this.scrollDown();
        };
        vv.addEventListener("resize", this.onViewport);
        vv.addEventListener("scroll", this.onViewport);
        this.onViewport();
    }

    stopFollowingKeyboard() {
        const vv = window.visualViewport;
        if (vv && this.onViewport) {
            vv.removeEventListener("resize", this.onViewport);
            vv.removeEventListener("scroll", this.onViewport);
        }
    }

    scrollDown() {
        const el = this.listRef.el;
        if (el) {
            el.scrollTop = el.scrollHeight;
        }
    }

    onInput(ev) {
        this.state.text = ev.target.value;
        // Grow with the text, up to the CSS max-height.
        ev.target.style.height = "auto";
        ev.target.style.height = `${ev.target.scrollHeight}px`;
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.send();
        }
    }

    async send(text) {
        const question = (text ?? this.state.text).trim();
        if (!question || this.state.sending) {
            return;
        }
        this.state.text = "";
        if (this.inputRef.el) {
            this.inputRef.el.value = "";
            this.inputRef.el.style.height = "";
        }
        // Show the question right away, with a "typing" bubble until the answer arrives.
        this.state.messages = [...this.state.messages, { role: "user", text: question }];
        this.state.sending = true;
        try {
            const result = await this.orm.call(MODEL, "send", [question]);
            this.state.messages = result.messages;
            if (result.changed.includes("shopping")) {
                this.notification.add(_t("Shopping List updated"), { type: "success" });
            }
            if (result.changed.includes("data")) {
                this.notification.add(_t("Saved"), { type: "success" });
            }
            if (result.changed.length) {
                this.props.onChanged();
            }
        } catch (error) {
            this.state.messages = [
                ...this.state.messages,
                { role: "assistant", text: _t("Could not send it. Try again.") },
            ];
            throw error;
        } finally {
            this.state.sending = false;
        }
    }

    togglePush() {
        this.state.showPush = !this.state.showPush;
    }

    async newChat() {
        const data = await this.orm.call(MODEL, "reset_chat", []);
        this.state.messages = data.messages;
    }
}

// Round button with Claude's mark, bottom-right over every screen; opens the chat sheet.
export class FamilyChatFab extends Component {
    static template = "family_ai.ChatFab";
    static components = { FamilyChatPanel };
    static props = {};

    setup() {
        this.action = useService("action");
        this.state = useState({ open: false });
        this.changed = false;
        useBus(this.env.bus, OPEN_CHAT_EVENT, () => this.open());
    }

    open() {
        this.state.open = true;
    }

    onChanged() {
        this.changed = true;
    }

    close() {
        this.state.open = false;
        if (this.changed) {
            // The screen behind may show what the assistant has just written down.
            this.changed = false;
            this.action.doAction("soft_reload");
        }
    }
}

registry.category("main_components").add("FamilyChatFab", { Component: FamilyChatFab });
