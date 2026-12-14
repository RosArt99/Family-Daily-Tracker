/** @odoo-module **/

import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { CryptoChart } from "./crypto_chart";
import { useService } from "@web/core/utils/hooks";

const MODEL = "finance.crypto.lot";

export function usd(value, decimals = 2) {
    return (value || 0).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

// Coin amounts: as many decimals as they need (0.01306, 1 282), nothing more.
export function qty(value) {
    return (value || 0).toLocaleString("en-US", { maximumFractionDigits: 8 });
}

// Prices: a dollar or more with cents, below a dollar (XRP) with four decimals.
export function price(value) {
    return usd(value, Math.abs(value) >= 1000 ? 2 : Math.abs(value) >= 1 ? 2 : 4);
}

// Server datetimes are UTC "YYYY-MM-DD HH:MM:SS".
function fromUtc(text) {
    return text ? new Date(text.replace(" ", "T") + "Z") : null;
}

function toUtc(local) {
    return local ? new Date(local).toISOString().replace("T", " ").slice(0, 19) : false;
}

function toLocalInput(date) {
    const d = date || new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ---------------------------------------------------------------------------------------------
// Add / edit a purchase (one order from the exchange).
// ---------------------------------------------------------------------------------------------
export class CryptoLotDialog extends Component {
    static template = "family_finance.CryptoLotDialog";
    static components = { Dialog };
    static props = {
        coins: Array,
        lot: { type: Object, optional: true },
        coinId: { type: Number, optional: true },
        onSaved: Function,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        const lot = this.props.lot;
        this.state = useState({
            assetId: lot ? lot.asset_id : this.props.coinId || this.props.coins[0].id,
            date: toLocalInput(lot ? fromUtc(lot.date) : null),
            quantity: lot ? String(lot.quantity) : "",
            price: lot ? String(lot.price) : "",
            fee: lot && lot.fee ? String(lot.fee) : "",
            feeIn: lot ? lot.fee_in : "coin",
            total: lot && lot.total ? String(lot.total) : "",
            quote: lot ? lot.quote : "USDT",
            orderType: lot ? lot.order_type : "market",
            orderNo: lot ? lot.order_no : "",
            notes: lot ? lot.notes : "",
            error: "",
            busy: false,
        });
    }

    // Named "selected", not "coin": the coin buttons loop over "c", and a getter called "coin"
    // would win over the loop variable in the template (every button showed BTC).
    get dialogTitle() {
        return this.props.lot ? _t("Edit purchase") : _t("Add purchase");
    }

    get selected() {
        return this.props.coins.find((c) => c.id === this.state.assetId);
    }

    num(text) {
        const n = parseFloat(String(text || "").replace(/\s/g, "").replace(",", "."));
        return Number.isFinite(n) ? n : 0;
    }

    // What the order cost if "Total" is left empty.
    get estimatedTotal() {
        const base = this.num(this.state.quantity) * this.num(this.state.price);
        return base + (this.state.feeIn === "usd" ? this.num(this.state.fee) : 0);
    }

    onNumber(ev, field) {
        const cleaned = ev.target.value.replace(/[^\d.,]/g, "");
        ev.target.value = cleaned;
        this.state[field] = cleaned;
    }

    async save() {
        const { state } = this;
        if (this.num(state.quantity) <= 0 || this.num(state.price) <= 0) {
            state.error = _t("Fill in the amount and the price.");
            return;
        }
        state.busy = true;
        try {
            const data = await this.orm.call(MODEL, "save_lot", [{
                id: this.props.lot ? this.props.lot.id : false,
                asset_id: state.assetId,
                date: toUtc(state.date),
                quantity: this.num(state.quantity),
                price: this.num(state.price),
                fee: this.num(state.fee),
                fee_in: state.feeIn,
                total: this.num(state.total),
                quote: state.quote,
                order_type: state.orderType,
                order_no: state.orderNo,
                notes: state.notes,
            }]);
            this.props.onSaved(data);
            this.props.close();
        } finally {
            state.busy = false;
        }
    }

    usd(v) {
        return usd(v);
    }
}

// ---------------------------------------------------------------------------------------------
// The Crypto screen: total value, a value-over-time chart per coin, and every coin with its lots.
// ---------------------------------------------------------------------------------------------
export class FinanceCrypto extends Component {
    static template = "family_finance.FinanceCrypto";
    static components = { CryptoChart };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.fileRef = useRef("file");
        this.state = useState({ data: null, open: {}, loading: false, reading: 0, chartKey: 0 });
        onWillStart(() => this.load());
    }

    // The chart keeps its own zoom; a new key re-creates it when the data changes.
    setData(data) {
        this.state.data = data;
        this.state.chartKey++;
    }

    async load() {
        this.state.loading = true;
        try {
            this.setData(await this.orm.call(MODEL, "get_portfolio", []));
        } finally {
            this.state.loading = false;
        }
    }

    // ---- formatting
    usd(v, d) {
        return usd(v, d);
    }
    qty(v) {
        return qty(v);
    }
    price(v) {
        return price(v);
    }
    sign(v) {
        return v < 0 ? "−" : "+";
    }
    pnlClass(v) {
        return v < 0 ? "o_down" : "o_up";
    }
    lotDate(text) {
        const d = fromUtc(text);
        return d ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
    }
    get updated() {
        const coin = this.state.data.coins.find((c) => c.price_at);
        const d = coin && fromUtc(coin.price_at);
        return d ? d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "";
    }

    // ---- purchases from screenshots of the exchange order (read by the assistant)
    pickScreenshots() {
        this.fileRef.el.value = "";
        this.fileRef.el.click();
    }

    readFile(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve({ type: file.type || "image/jpeg", data: reader.result.split(",")[1] });
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    async onScreenshots(ev) {
        const files = [...ev.target.files];
        if (!files.length) {
            return;
        }
        this.state.reading = files.length;
        try {
            const images = await Promise.all(files.map((file) => this.readFile(file)));
            const result = await this.orm.call(MODEL, "add_from_screenshots", [images]);
            this.setData(result.portfolio);
            for (const r of result.results) {
                this.notification.add(`${r.label}: ${r.message}`, { type: r.ok ? "success" : "warning" });
            }
        } finally {
            this.state.reading = 0;
        }
    }

    // ---- coins and lots
    toggle(coin) {
        this.state.open[coin.id] = !this.state.open[coin.id];
    }

    get coinsHeld() {
        return this.state.data.coins.filter((c) => c.lots.length);
    }

    get coinsList() {
        return this.state.data.coins.map(({ id, symbol, name, color }) => ({ id, symbol, name, color }));
    }

    addLot(coinId) {
        this.dialog.add(CryptoLotDialog, {
            coins: this.coinsList,
            coinId,
            onSaved: (data) => this.setData(data),
        });
    }

    editLot(coin, lot) {
        this.dialog.add(CryptoLotDialog, {
            coins: this.coinsList,
            lot: { ...lot, asset_id: coin.id },
            onSaved: (data) => this.setData(data),
        });
    }

    deleteLot(coin, lot) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete purchase"),
            body: _t("Delete the %(qty)s %(coin)s bought on %(date)s?", { qty: qty(lot.quantity), coin: coin.symbol, date: this.lotDate(lot.date) }),
            confirmLabel: _t("Delete"),
            confirm: async () => {
                this.setData(await this.orm.call(MODEL, "delete_lot", [lot.id]));
            },
            cancel: () => {},
        });
    }

    // ---- sales: always of one purchase
    sellLot(coin, lot) {
        this.dialog.add(CryptoSaleDialog, { coin, lot, onSaved: (data) => this.setData(data) });
    }

    editSale(coin, lot, sale) {
        this.dialog.add(CryptoSaleDialog, { coin, lot, sale, onSaved: (data) => this.setData(data) });
    }

    deleteSale(coin, sale) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete sale"),
            body: _t("Delete the sale of %(qty)s %(coin)s on %(date)s?", { qty: qty(sale.quantity), coin: coin.symbol, date: this.lotDate(sale.date) }),
            confirmLabel: _t("Delete"),
            confirm: async () => {
                this.setData(await this.orm.call(MODEL, "delete_sale", [sale.id]));
            },
            cancel: () => {},
        });
    }
}

// ---------------------------------------------------------------------------------------------
// Sell (part of) one purchase - by hand or from a screenshot of the sell order.
// ---------------------------------------------------------------------------------------------
export class CryptoSaleDialog extends Component {
    static template = "family_finance.CryptoSaleDialog";
    static components = { Dialog };
    static props = {
        coin: Object,
        lot: Object,
        sale: { type: Object, optional: true },
        onSaved: Function,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.fileRef = useRef("file");
        const { lot, sale } = this.props;
        // Selling everything that is left: what the exchange shows is the ordered amount.
        const all = lot.sold ? lot.remaining : lot.quantity;
        this.state = useState({
            date: toLocalInput(sale ? fromUtc(sale.date) : null),
            quantity: String(sale ? sale.quantity : all),
            price: sale ? String(sale.price) : "",
            fee: sale && sale.fee ? String(sale.fee) : "",
            feeIn: sale ? sale.fee_in : "usd",
            total: sale && sale.total ? String(sale.total) : "",
            quote: sale ? sale.quote : "USDT",
            orderNo: sale ? sale.order_no : "",
            notes: sale ? sale.notes : "",
            error: "",
            info: "",
            busy: false,
            reading: false,
        });
    }

    num(text) {
        const n = parseFloat(String(text || "").replace(/\s/g, "").replace(",", "."));
        return Number.isFinite(n) ? n : 0;
    }

    onNumber(ev, field) {
        const cleaned = ev.target.value.replace(/[^\d.,]/g, "");
        ev.target.value = cleaned;
        this.state[field] = cleaned;
    }

    // Live result: what comes in minus what this part of the purchase cost.
    get preview() {
        const { lot } = this.props;
        const q = this.num(this.state.quantity);
        const price = this.num(this.state.price);
        if (!q || !price) {
            return null;
        }
        const total = this.num(this.state.total) || q * price;
        const fee = this.num(this.state.fee);
        const proceeds = total - (this.state.feeIn === "usd" ? fee : fee * price);
        const cost = lot.cost * Math.min(1, q / lot.net_quantity);
        const profit = proceeds - cost;
        return { proceeds, cost, profit, pct: cost ? (profit / cost) * 100 : 0 };
    }

    usd(v) {
        return usd(v);
    }

    qty(v) {
        return qty(v);
    }

    get dialogTitle() {
        return (this.props.sale ? _t("Edit sale") : _t("Sell")) + " " + this.props.coin.symbol;
    }

    pickScreenshot() {
        this.fileRef.el.value = "";
        this.fileRef.el.click();
    }

    async onScreenshot(ev) {
        const file = ev.target.files[0];
        if (!file) {
            return;
        }
        this.state.reading = true;
        this.state.error = "";
        this.state.info = "";
        try {
            const data = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(reader.result.split(",")[1]);
                reader.onerror = reject;
                reader.readAsDataURL(file);
            });
            const r = await this.orm.call(MODEL, "read_order_screenshot", [{ type: file.type || "image/jpeg", data }]);
            if (!r.ok) {
                this.state.error = _t("Could not use it: %s", r.message);
                return;
            }
            if (r.symbol !== this.props.coin.symbol) {
                this.state.error = _t("That is a %(found)s order, not %(coin)s.", { found: r.symbol, coin: this.props.coin.symbol });
                return;
            }
            Object.assign(this.state, {
                date: toLocalInput(fromUtc(r.date)),
                quantity: String(r.quantity),
                price: String(r.price),
                fee: r.fee ? String(r.fee) : "",
                feeIn: r.fee_in,
                total: r.total ? String(r.total) : "",
                quote: r.quote,
                orderNo: r.order_no,
            });
            this.state.info = r.side === "sell"
                ? _t("Filled in from the screenshot - check and save.")
                : _t("Careful: this screenshot looks like a BUY order.");
        } finally {
            this.state.reading = false;
        }
    }

    async save() {
        const { state } = this;
        if (this.num(state.quantity) <= 0 || this.num(state.price) <= 0) {
            state.error = _t("Fill in the amount and the price.");
            return;
        }
        state.busy = true;
        try {
            const data = await this.orm.call(MODEL, "save_sale", [{
                id: this.props.sale ? this.props.sale.id : false,
                lot_id: this.props.lot.id,
                date: toUtc(state.date),
                quantity: this.num(state.quantity),
                price: this.num(state.price),
                fee: this.num(state.fee),
                fee_in: state.feeIn,
                total: this.num(state.total),
                quote: state.quote,
                order_no: state.orderNo,
                notes: state.notes,
            }]);
            this.props.onSaved(data);
            this.props.close();
        } finally {
            state.busy = false;
        }
    }
}

registry.category("actions").add("family_finance.crypto", FinanceCrypto);
