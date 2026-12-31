/** @odoo-module **/

import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";

// One friendly "Add ..." window for every Finance record (the same look as the Gym & Fit
// weight/exercise dialogs, in blue): a big coloured header with the amount, then soft cards -
// who, what kind, date, receipt photos, notes. The same window edits an existing record.
//
// KINDS drives what is shown; everything else is shared.
export const KINDS = {
    bill: {
        model: "finance.bill",
        title: _t("Groceries bill"),
        icon: "fa-shopping-basket",
        heroLabel: _t("Bill total"),
        amountField: "total_amount",
    },
    housing: {
        model: "finance.housing",
        title: _t("Housing payment"),
        icon: "fa-home",
        heroLabel: _t("Amount"),
        amountField: "amount",
    },
    income: {
        model: "finance.income",
        title: _t("Income"),
        icon: "fa-arrow-down",
        heroLabel: _t("Amount received"),
        amountField: "amount",
    },
    saving: {
        model: "finance.saving",
        title: _t("Savings"),
        icon: "fa-university",
        heroLabel: _t("Amount"),
        amountField: "amount",
    },
    // The plain expense categories all live in finance.expense, told apart by `category`.
    personal_care: expenseKind("personal_care", _t("Personal care"), "fa-shower", _t("Shower gel, toothpaste..."),
        ["Shower gel", "Toothpaste", "Shampoo", "Deodorant", "Cosmetics", "Pharmacy"]),
    subscriptions: expenseKind("subscriptions", _t("Subscription"), "fa-repeat", _t("Netflix, Spotify, phone..."),
        ["Netflix", "Spotify", "YouTube", "iCloud", "Phone", "Gym pass"]),
    restaurants: expenseKind("restaurants", _t("Restaurant"), "fa-cutlery", _t("Where did you eat?"), []),
    clothes: expenseKind("clothes", _t("Clothes"), "fa-tag", _t("What did you buy?"), []),
    car: expenseKind("car", _t("Car expense"), "fa-car", _t("Fuel, service..."),
        ["Fuel", "Service", "Insurance", "Parking", "Tires", "Car wash"]),
    other: expenseKind("other", _t("Expense"), "fa-ellipsis-h", _t("What was it?"), []),
};

function expenseKind(category, title, icon, placeholder, presets) {
    return {
        model: "finance.expense", category, title, icon, heroLabel: _t("Amount"),
        amountField: "amount", titlePlaceholder: placeholder, presets,
    };
}

export const EXPENSE_KINDS = ["personal_care", "subscriptions", "restaurants", "clothes", "car", "other"];

// Which dialog handles which model (finance_views.js uses this to take over "New" / card click).
// finance.expense is not here: its kind depends on the record's category.
export const KIND_BY_MODEL = Object.fromEntries(
    Object.entries(KINDS)
        .filter(([kind]) => !EXPENSE_KINDS.includes(kind))
        .map(([kind, k]) => [k.model, kind])
);

// Every spending category, in display order: the Expenses screen's big buttons and the
// "+ Add" picker. `kind` picks the entry dialog, `action` the list that browses them.
export const CATEGORIES = [
    { key: "groceries", kind: "bill", label: _t("Groceries"), hint: _t("Bills, food & household items"),
      icon: "fa-shopping-basket", action: "family_finance.action_finance_bill" },
    { key: "housing", kind: "housing", label: _t("Housing"), hint: _t("Rent & utilities"),
      icon: "fa-home", action: "family_finance.action_finance_housing" },
    { key: "personal_care", kind: "personal_care", label: _t("Personal care"), hint: _t("Hygiene & body care"),
      icon: "fa-shower", action: "family_finance.action_finance_expense_personal_care" },
    { key: "subscriptions", kind: "subscriptions", label: _t("Subscriptions"), hint: _t("Streaming, phone, memberships"),
      icon: "fa-repeat", action: "family_finance.action_finance_expense_subscriptions" },
    { key: "restaurants", kind: "restaurants", label: _t("Restaurants"), hint: _t("Eating out, cafés, delivery"),
      icon: "fa-cutlery", action: "family_finance.action_finance_expense_restaurants" },
    { key: "clothes", kind: "clothes", label: _t("Clothes"), hint: _t("Clothes & shoes"),
      icon: "fa-tag", action: "family_finance.action_finance_expense_clothes" },
    { key: "car", kind: "car", label: _t("Car"), hint: _t("Fuel, service, insurance"),
      icon: "fa-car", action: "family_finance.action_finance_expense_car" },
    { key: "other", kind: "other", label: _t("Other"), hint: _t("Anything else"),
      icon: "fa-ellipsis-h", action: "family_finance.action_finance_expense_other" },
];

const HOUSING_KINDS = [
    ["rent", _t("Rent")],
    ["utilities", _t("Utilities")],
    ["electricity", _t("Electricity")],
    ["internet", _t("Internet")],
    ["other", _t("Other")],
];
const INCOME_SOURCES = [
    ["salary", _t("Salary")],
    ["bonus", _t("Bonus")],
    ["other", _t("Other")],
];
const MAX_PHOTO_SIDE = 1600;

// Accepts "12", "12.5" or "12,5" (phone keyboards); anything else counts as 0.
function num(value) {
    const n = parseFloat(String(value).replace(",", "."));
    return Number.isFinite(n) ? n : 0;
}

function decimalOnly(ev) {
    const cleaned = ev.target.value.replace(/[^\d.,]/g, "");
    ev.target.value = cleaned;
    return cleaned;
}

function shown(value) {
    return String(Math.round(value * 100) / 100);
}

function todayString() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// A phone photo is 3-6 MB; shrink it to what a receipt needs before it travels to the server.
export function shrinkImage(file, maxSide = MAX_PHOTO_SIDE) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(reader.error);
        reader.onload = () => {
            const img = new Image();
            img.onerror = () => reject(new Error("Not an image"));
            img.onload = () => {
                const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
                const canvas = document.createElement("canvas");
                canvas.width = Math.round(img.width * scale);
                canvas.height = Math.round(img.height * scale);
                canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
                resolve(canvas.toDataURL("image/jpeg", 0.82));
            };
            img.src = reader.result;
        };
        reader.readAsDataURL(file);
    });
}

let currenciesPromise = null;
// { base: {id, name, symbol, position, decimals}, list: [same, ...every active currency] }
function loadCurrencies(orm) {
    if (!currenciesPromise) {
        currenciesPromise = orm.call("finance.overview", "get_currencies", []);
    }
    return currenciesPromise;
}

// A payment abroad may have just switched a new currency on.
export function forgetCurrencies() {
    currenciesPromise = null;
}

export class FinanceEntryDialog extends Component {
    static template = "family_finance.EntryDialog";
    static components = { Dialog };
    static props = {
        kind: String,
        resId: { type: Number, optional: true },
        defaults: { type: Object, optional: true },
        onSaved: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.dialogService = useService("dialog");
        this.cfg = KINDS[this.props.kind];
        this.fileRef = useRef("file");
        this.housingKinds = HOUSING_KINDS;
        this.incomeSources = INCOME_SOURCES;
        const defaults = this.props.defaults || {};
        this.state = useState({
            currency: { symbol: "", position: "before" },
            base: { id: 0, symbol: "", position: "before" },
            currencies: [],
            currencyId: 0,
            rate: "",
            rateNote: "",
            amount: "",
            household: "",
            personal: "",
            storeText: "",
            stores: [],
            date: todayString(),
            period: todayString().slice(0, 7),
            userId: session.uid || session.user_id,
            users: [],
            titleText: "",
            titles: [],
            housingKind: "rent",
            source: "salary",
            savingKind: defaults.savingKind || "deposit",
            // What is left of this person's income in the month (a transfer cannot be more).
            available: null,
            availableMonth: "",
            planId: false,
            plans: [],
            notes: "",
            photos: [],
            removedPhotoIds: [],
            zoom: "",
            error: "",
            saving: false,
        });
        onWillStart(() => this.load());
    }

    get isEdit() {
        return Boolean(this.props.resId);
    }

    get kind() {
        return this.props.kind;
    }

    get dialogTitle() {
        return (this.isEdit ? _t("Edit ") : _t("Add ")) + this.cfg.title.toLowerCase();
    }

    // ------------------------------------------------------------------ loading

    async load() {
        const { state } = this;
        const jobs = [
            loadCurrencies(this.orm).then((c) => {
                state.base = c.base;
                state.currency = c.base;
                state.currencyId = c.base.id;
                state.currencies = c.list;
            }),
        ];
        jobs.push(this.orm.call("finance.overview", "get_family_users", []).then((users) => (state.users = users)));
        if (this.kind === "bill") {
            jobs.push(this.loadStores());
        }
        if (this.isExpense) {
            jobs.push(this.loadTitles());
        }
        if (this.kind === "saving") {
            jobs.push(
                this.orm
                    .searchRead("finance.plan", [["state", "in", ["planning", "saving"]]], ["name"], { order: "name" })
                    .then((plans) => (state.plans = plans))
            );
        }
        await Promise.all(jobs);
        if (this.isEdit) {
            await this.loadRecord();
        } else {
            // Salary comes in hryvnias, savings sit in dollars (USDT); spending is zlotys unless
            // you pick another currency (a tutor paid in hryvnias, a dollar subscription...).
            const wanted = { income: "UAH", saving: "USD" }[this.kind];
            const match = state.currencies.find((c) => c.name === wanted);
            if (match) {
                await this.setCurrency(match.id);
            } else {
                state.rate = "1";
            }
        }
        await this.refreshAvailable();
    }

    get isExpense() {
        return EXPENSE_KINDS.includes(this.kind);
    }

    // Quick picks for "What": the category's usual things first, then what you entered lately.
    async loadTitles() {
        const recent = await this.orm.searchRead(
            "finance.expense",
            [["category", "=", this.cfg.category], ["title", "!=", false]],
            ["title"],
            { order: "date desc, id desc", limit: 80 }
        );
        const seen = new Set();
        this.state.titles = [...this.cfg.presets, ...recent.map((r) => r.title)].filter((title) => {
            const key = title.toLowerCase();
            if (seen.has(key)) {
                return false;
            }
            seen.add(key);
            return true;
        });
    }

    // Stores you shopped at most recently come first.
    async loadStores() {
        const [stores, recent] = await Promise.all([
            this.orm.searchRead("finance.store", [], ["name"], { order: "name" }),
            this.orm.searchRead("finance.bill", [["store_id", "!=", false]], ["store_id"], {
                order: "date desc, id desc",
                limit: 80,
            }),
        ]);
        const rank = new Map();
        recent.forEach((bill) => {
            if (!rank.has(bill.store_id[0])) {
                rank.set(bill.store_id[0], rank.size);
            }
        });
        this.state.stores = stores.sort(
            (a, b) => (rank.has(a.id) ? rank.get(a.id) : 1e6) - (rank.has(b.id) ? rank.get(b.id) : 1e6)
        );
    }

    async loadRecord() {
        const { state } = this;
        const [rec] = await this.orm.read(this.cfg.model, [this.props.resId], []);
        state.amount = shown(rec[this.cfg.amountField]);
        state.notes = rec.notes || "";
        if (rec.date) {
            state.date = rec.date;
        }
        if (rec.user_id) {
            state.userId = rec.user_id[0];
        }
        if (this.kind === "bill") {
            state.household = rec.household_amount ? shown(rec.household_amount) : "";
            state.personal = rec.personal_amount ? shown(rec.personal_amount) : "";
            state.storeText = rec.store_id ? rec.store_id[1] : "";
        }
        if (this.isExpense) {
            state.titleText = rec.title || "";
        }
        if (this.kind === "housing") {
            state.housingKind = rec.kind;
            state.period = rec.period.slice(0, 7);
        }
        this.applyCurrency(rec.currency_id[0]);
        state.rate = this.trimRate(rec.rate);
        state.rateNote = _t("Saved rate");
        if (this.kind === "income") {
            state.source = rec.source;
        }
        if (this.kind === "saving") {
            state.savingKind = rec.kind;
            state.planId = rec.plan_id ? rec.plan_id[0] : false;
        }
        if (rec.photo_ids && rec.photo_ids.length) {
            state.photos = rec.photo_ids.map((id) => ({
                id,
                thumb: `/web/image/finance.photo/${id}/image/256x256`,
                full: `/web/image/finance.photo/${id}/image`,
            }));
        }
    }

    // ------------------------------------------------------------------ input helpers

    // ---- currency & exchange rate ----
    get isForeign() {
        return this.state.currencyId !== this.state.base.id;
    }

    get baseValue() {
        return num(this.state.amount) * num(this.state.rate);
    }

    trimRate(value) {
        return String(Math.round(value * 1e6) / 1e6);
    }

    applyCurrency(id) {
        const currency = this.state.currencies.find((c) => c.id === id);
        if (currency) {
            this.state.currencyId = id;
            this.state.currency = currency;
        }
    }

    async setCurrency(id) {
        this.applyCurrency(id);
        await this.refreshRate();
    }

    // Official National Bank of Ukraine rate for the entry's date, converted to the base
    // currency on the server; the field stays editable (you may have exchanged at another rate).
    async refreshRate() {
        const { state } = this;
        if (!this.isForeign) {
            state.rate = "1";
            state.rateNote = "";
            return;
        }
        const ticket = (this.rateTicket = (this.rateTicket || 0) + 1);
        state.rateNote = _t("Getting the NBU rate...");
        const result = await this.orm.call("finance.fx.rate", "get_rate", [state.currencyId], {
            date: state.date || todayString(),
        });
        if (ticket !== this.rateTicket) {
            return; // a newer request superseded this one
        }
        if (result.rate) {
            state.rate = this.trimRate(result.rate);
            state.rateNote = _t("NBU rate for ") + result.date;
        } else {
            state.rate = "";
            state.rateNote = _t("Could not get the rate - enter it by hand.");
        }
    }

    onDateChanged() {
        this.refreshAvailable();
        return this.refreshRate();
    }

    // ---- transfer limit (savings): you can only put aside what is left of your income ----
    get limited() {
        return this.kind === "saving" && this.state.savingKind === "deposit";
    }

    async refreshAvailable() {
        if (this.kind !== "saving") {
            return;
        }
        const { state } = this;
        const result = await this.orm.call("finance.overview", "get_available_to_save", [
            state.userId,
            state.date || todayString(),
            this.props.resId || false,
        ]);
        state.available = result.available;
        state.availableMonth = result.month;
    }

    setUser(id) {
        this.state.userId = id;
        this.refreshAvailable();
    }

    // The limit in the currency being typed (the limit itself is in the base currency).
    get availableHere() {
        const rate = this.isForeign ? num(this.state.rate) : 1;
        return rate > 0 && this.state.available !== null ? this.state.available / rate : 0;
    }

    useMax() {
        this.state.amount = String(Math.floor(this.availableHere * 100) / 100);
    }

    onRateInput(ev) {
        this.state.rate = decimalOnly(ev);
        this.state.rateNote = _t("Entered by hand");
    }

    onAmountInput(ev) {
        this.state.amount = decimalOnly(ev);
    }

    onHouseholdInput(ev) {
        this.state.household = decimalOnly(ev);
    }

    onPersonalInput(ev) {
        this.state.personal = decimalOnly(ev);
    }

    get hasPhotos() {
        return this.kind === "bill" || this.kind === "housing" || this.isExpense;
    }

    get whoLabel() {
        return {
            income: _t("Whose income"),
            saving: _t("From whose income"),
        }[this.kind] || _t("Paid by");
    }

    get householdValue() {
        return num(this.state.household);
    }

    get personalValue() {
        return num(this.state.personal);
    }

    get food() {
        return Math.max(num(this.state.amount) - num(this.state.household) - num(this.state.personal), 0);
    }

    money(value) {
        const { symbol, position } = this.state.currency;
        const text = (Math.round(value * 100) / 100).toFixed(2);
        return position === "before" ? `${symbol}${text}` : `${text} ${symbol}`;
    }

    moneyBase(value) {
        const { symbol, position } = this.state.base;
        const text = (Math.round(value * 100) / 100).toFixed(2);
        return position === "before" ? `${symbol}${text}` : `${text} ${symbol}`;
    }

    // ---- store picker (bill) ----
    get typedStore() {
        return this.state.storeText.trim();
    }

    get selectedStore() {
        const name = this.typedStore.toLowerCase();
        return name ? this.state.stores.find((s) => s.name.toLowerCase() === name) : undefined;
    }

    get isNewStore() {
        return Boolean(this.typedStore) && !this.selectedStore;
    }

    get storeSuggestions() {
        const name = this.typedStore.toLowerCase();
        return this.state.stores.filter((s) => !name || s.name.toLowerCase().includes(name)).slice(0, 12);
    }

    // ---- photos ----
    pickPhoto() {
        this.fileRef.el.click();
    }

    async onPhotosChosen(ev) {
        const files = [...ev.target.files];
        ev.target.value = "";
        for (const file of files) {
            try {
                const url = await shrinkImage(file);
                this.state.photos.push({ thumb: url, full: url, data: url.split(",")[1] });
            } catch (error) {
                this.state.error = _t("That file could not be read as a photo.");
            }
        }
    }

    removePhoto(photo) {
        this.state.photos = this.state.photos.filter((p) => p !== photo);
        if (photo.id) {
            this.state.removedPhotoIds.push(photo.id);
        }
    }

    zoom(photo) {
        this.state.zoom = photo.full;
    }

    // ------------------------------------------------------------------ save / delete

    photoCommands() {
        return [
            ...this.state.photos.filter((p) => p.data).map((p) => [0, 0, { image: p.data }]),
            ...this.state.removedPhotoIds.map((id) => [2, id]),
        ];
    }

    // Currency of the entry and the rate to the base currency (1 when it is the base itself).
    currencyVals() {
        if (this.isForeign && num(this.state.rate) <= 0) {
            throw new Error(_t("Enter the exchange rate."));
        }
        return { currency_id: this.state.currencyId, rate: this.isForeign ? num(this.state.rate) : 1 };
    }

    async buildValues() {
        const { state } = this;
        const amount = num(state.amount);
        const notes = state.notes.trim() || false;
        if (this.isExpense) {
            if (amount <= 0) {
                throw new Error(_t("Enter the amount."));
            }
            return {
                category: this.cfg.category, title: state.titleText.trim() || false, amount,
                date: state.date, user_id: state.userId, notes, photo_ids: this.photoCommands(),
                ...this.currencyVals(),
            };
        }
        switch (this.kind) {
            case "bill": {
                if (amount <= 0) {
                    throw new Error(_t("Enter the bill total."));
                }
                const household = num(state.household);
                const personal = num(state.personal);
                if (household + personal > amount) {
                    throw new Error(_t("Household and personal care together can't be more than the bill total."));
                }
                let storeId = this.selectedStore ? this.selectedStore.id : false;
                if (!storeId && this.typedStore) {
                    [storeId] = await this.orm.create("finance.store", [{ name: this.typedStore }]);
                }
                return {
                    total_amount: amount, household_amount: household, personal_amount: personal, store_id: storeId,
                    date: state.date, user_id: state.userId, notes, photo_ids: this.photoCommands(),
                    ...this.currencyVals(),
                };
            }
            case "housing":
                if (amount <= 0) {
                    throw new Error(_t("Enter the amount."));
                }
                return {
                    kind: state.housingKind, amount, date: state.date, period: `${state.period}-01`,
                    user_id: state.userId, notes, photo_ids: this.photoCommands(),
                    ...this.currencyVals(),
                };
            case "income":
                this.checkCurrencyInput(amount);
                return {
                    amount, source: state.source, date: state.date, user_id: state.userId, notes,
                    currency_id: state.currencyId, rate: this.isForeign ? num(state.rate) : 1,
                };
            case "saving":
                this.checkCurrencyInput(amount);
                if (this.limited && state.available !== null && amount * (this.isForeign ? num(state.rate) : 1) > state.available + 0.005) {
                    throw new Error(
                        _t("You can transfer at most %s from the income of %s.", this.moneyBase(state.available), state.availableMonth)
                    );
                }
                return {
                    amount, kind: state.savingKind, date: state.date, user_id: state.userId,
                    plan_id: state.planId || false, notes,
                    currency_id: state.currencyId, rate: this.isForeign ? num(state.rate) : 1,
                };
        }
    }

    checkCurrencyInput(amount) {
        if (amount <= 0) {
            throw new Error(_t("Enter the amount."));
        }
        if (this.isForeign && num(this.state.rate) <= 0) {
            throw new Error(_t("Enter the exchange rate."));
        }
    }

    async save() {
        this.state.error = "";
        this.state.saving = true;
        try {
            const vals = await this.buildValues();
            if (this.isEdit) {
                await this.orm.write(this.cfg.model, [this.props.resId], vals);
            } else {
                await this.orm.create(this.cfg.model, [vals]);
            }
            if (this.props.onSaved) {
                this.props.onSaved();
            }
            this.props.close();
        } catch (error) {
            // Our own validation messages are plain Errors; server errors carry their own dialog.
            if (error && error.message && !error.data) {
                this.state.error = error.message;
            } else {
                throw error;
            }
        } finally {
            this.state.saving = false;
        }
    }

    askDelete() {
        this.dialogService.add(ConfirmationDialog, {
            title: _t("Delete this entry?"),
            body: _t("It will be removed for good."),
            confirmLabel: _t("Delete"),
            cancelLabel: _t("Keep it"),
            confirm: async () => {
                await this.orm.unlink(this.cfg.model, [this.props.resId]);
                if (this.props.onSaved) {
                    this.props.onSaved();
                }
                this.props.close();
            },
            cancel: () => {},
        });
    }
}

// Monthly limits, one per category plus an overall one.
export const LIMIT_ROWS = [
    ["groceries", _t("Groceries per month")],
    ["housing", _t("Housing per month")],
    ["personal_care", _t("Personal care per month")],
    ["subscriptions", _t("Subscriptions per month")],
    ["restaurants", _t("Restaurants per month")],
    ["clothes", _t("Clothes per month")],
    ["car", _t("Car per month")],
    ["other", _t("Other per month")],
    ["total", _t("All spending per month")],
];

export class FinanceLimitsDialog extends Component {
    static template = "family_finance.LimitsDialog";
    static components = { Dialog };
    static props = { onSaved: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.rows = LIMIT_ROWS;
        this.state = useState({
            currency: { symbol: "", position: "before" },
            values: {},
            error: "",
            saving: false,
        });
        onWillStart(async () => {
            const [currencies, limits] = await Promise.all([
                loadCurrencies(this.orm),
                this.orm.call("finance.budget", "get_limits", []),
            ]);
            this.state.currency = currencies.base;
            for (const [key] of LIMIT_ROWS) {
                this.state.values[key] = limits[key] ? shown(limits[key]) : "";
            }
        });
    }

    onInput(ev, key) {
        this.state.values[key] = decimalOnly(ev);
    }

    async save() {
        this.state.saving = true;
        try {
            const limits = {};
            for (const [key] of LIMIT_ROWS) {
                limits[key] = num(this.state.values[key]);
            }
            await this.orm.call("finance.budget", "set_limits", [limits]);
            if (this.props.onSaved) {
                this.props.onSaved();
            }
            this.props.close();
        } finally {
            this.state.saving = false;
        }
    }
}

// "+ Add expense": pick the category first (big buttons, like Shopping List & Stock), then the
// matching entry dialog opens.
export class FinanceCategoryPicker extends Component {
    static template = "family_finance.CategoryPicker";
    static components = { Dialog };
    static props = { onPick: Function, close: Function };

    setup() {
        this.categories = CATEGORIES;
    }

    pick(category) {
        this.props.close();
        this.props.onPick(category.kind);
    }
}
