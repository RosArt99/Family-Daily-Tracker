/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formView } from "@web/views/form/form_view";
import { FinanceEntryDialog, forgetCurrencies } from "./finance_dialogs";

// "3 payments to confirm" on Overview and Expenses; nothing when there are none.
export class PaymentsBanner extends Component {
    static template = "family_finance.PaymentsBanner";
    static props = { count: Number };

    setup() {
        this.actionService = useService("action");
    }

    open() {
        this.actionService.doAction("family_finance.action_finance_payments");
    }
}

// Apple Pay payments the phone reported: check the category, tap Add, done. Nothing here is an
// expense yet - adding one creates the real record on the server (finance.payment.confirm).
export class FinancePayments extends Component {
    static template = "family_finance.Payments";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.dialogService = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ payments: [], categories: [], busy: false });
        // Opened from a push there is no current app yet: be in Finance (its colour, its tabs).
        const menuService = useService("menu");
        const finance = menuService.getAll().find((m) => m.xmlid === "family_finance.menu_finance_root");
        if (finance && !menuService.getCurrentApp()) {
            menuService.setCurrentMenu(finance);
        }
        onWillStart(() => this.load());
    }

    async load() {
        // Keep what was already picked or typed on the other cards.
        const typed = Object.fromEntries(this.state.payments.map((p) => [p.id, p]));
        const data = await this.orm.call("finance.payment", "get_waiting", []);
        this.state.categories = data.categories;
        this.state.payments = data.payments.map((payment) => ({
            ...payment,
            askAmount: !payment.amount || payment.check_amount,
            typedAmount: payment.amount ? String(payment.amount) : "",
            ...(typed[payment.id] && {
                category: typed[payment.id].category || payment.category,
                typedAmount: typed[payment.id].typedAmount,
            }),
        }));
    }

    money(payment) {
        const { symbol, position, decimals } = payment.currency;
        const text = payment.amount.toLocaleString(undefined, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
        return position === "before" ? `${symbol}${text}` : `${text} ${symbol}`;
    }

    when(payment) {
        return deserializeDateTime(payment.paid_at).toFormat("d LLL, HH:mm");
    }

    amountOf(payment) {
        return payment.askAmount ? parseFloat(payment.typedAmount.replace(",", ".")) || 0 : payment.amount;
    }

    canAdd(payment) {
        return Boolean(payment.category) && this.amountOf(payment) > 0 && !this.state.busy;
    }

    onAmountInput(payment, ev) {
        ev.target.value = ev.target.value.replace(/[^\d.,]/g, "");
        payment.typedAmount = ev.target.value;
    }

    async run(job) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            return await job();
        } finally {
            this.state.busy = false;
        }
    }

    add(payment, edit = false) {
        return this.run(async () => {
            const { kind, id } = await this.orm.call("finance.payment", "confirm", [
                [payment.id],
                payment.category,
                this.amountOf(payment),
            ]);
            await this.load();
            if (edit) {
                forgetCurrencies();
                this.dialogService.add(FinanceEntryDialog, { kind, resId: id });
            } else {
                this.notification.add(_t("Added to expenses"), { type: "success" });
            }
        });
    }

    ignore(payment) {
        return this.run(async () => {
            await this.orm.call("finance.payment", "ignore", [[payment.id]]);
            await this.load();
            const close = this.notification.add(_t("Removed: %s", payment.merchant), {
                type: "info",
                buttons: [
                    {
                        name: _t("Undo"),
                        onClick: async () => {
                            close();
                            await this.orm.call("finance.payment", "restore", [[payment.id]]);
                            await this.load();
                        },
                    },
                ],
            });
        });
    }

    openOverview() {
        this.actionService.doAction("family_finance.action_finance_overview", { clearBreadcrumbs: true });
    }
}

registry.category("actions").add("family_finance.payments", FinancePayments);
// What a tapped push notification opens.
registry.category("views").add("finance_payments", { ...formView, Controller: FinancePayments });
