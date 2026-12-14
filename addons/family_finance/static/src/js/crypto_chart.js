/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";

const HEIGHT = 230;          // plot area, px
const PAD_TOP = 26;          // room for the B/S markers above the highest point
const MIN_SPAN = 6;          // can't zoom in closer than a week
const PERIODS = [
    { key: "1m", label: "1M", days: 31 },
    { key: "3m", label: "3M", days: 92 },
    { key: "6m", label: "6M", days: 183 },
    { key: "all", label: "All", days: 0 },
];
const UP = "#0ecb81";
const DOWN = "#f6465d";

function money(v) {
    return (v || 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function dayLabel(iso, withYear = false) {
    const options = withYear ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" };
    return new Date(iso + "T00:00:00").toLocaleDateString("en-GB", options);
}

// Value of each coin over time, Binance style: drag to move, pinch or mouse-wheel to zoom, tap or
// hover for the values of a day; green B / red S mark every purchase and sale on its coin's line.
// Plain SVG drawn at the real pixel size (no library), so markers stay round when zooming.
export class CryptoChart extends Component {
    static template = "family_finance.CryptoChart";
    static props = { chart: Object };

    setup() {
        this.rootRef = useRef("root");
        this.periods = PERIODS;
        const n = this.props.chart.days.length;
        this.state = useState({ width: 340, start: 0, end: Math.max(1, n - 1), hover: null, period: "all" });
        this.pointers = new Map();
        onMounted(() => {
            this.observer = new ResizeObserver(() => this.measure());
            this.observer.observe(this.rootRef.el);
            this.measure();
        });
        onWillUnmount(() => this.observer && this.observer.disconnect());
    }

    measure() {
        const el = this.rootRef.el;
        if (el && el.clientWidth) {
            this.state.width = el.clientWidth;
        }
    }

    get last() {
        return Math.max(1, this.props.chart.days.length - 1);
    }

    // ---- window (which days are on screen)
    setWindow(start, end) {
        const last = this.last;
        let span = Math.min(Math.max(end - start, Math.min(MIN_SPAN, last)), last);
        start = Math.min(Math.max(0, start), last - span);
        this.state.start = start;
        this.state.end = start + span;
    }

    setPeriod(period) {
        this.state.period = period.key;
        this.state.hover = null;
        const last = this.last;
        this.setWindow(period.days ? last - period.days : 0, last);
    }

    indexAt(px) {
        const { start, end, width } = this.state;
        return start + (px / width) * (end - start);
    }

    zoom(factor, px) {
        const { start, end } = this.state;
        const at = this.indexAt(px);
        this.setWindow(at - (at - start) * factor, at + (end - at) * factor);
        this.state.period = "";
    }

    // ---- gestures
    localX(ev) {
        return ev.clientX - this.rootRef.el.getBoundingClientRect().left;
    }

    onPointerDown(ev) {
        ev.currentTarget.setPointerCapture(ev.pointerId);
        this.pointers.set(ev.pointerId, { x: this.localX(ev), x0: this.localX(ev) });
        this.gesture = {
            start: this.state.start,
            end: this.state.end,
            moved: false,
            distance: this.pinchDistance(),
        };
    }

    pinchDistance() {
        const [a, b] = [...this.pointers.values()];
        return a && b ? Math.abs(a.x - b.x) : 0;
    }

    onPointerMove(ev) {
        const x = this.localX(ev);
        const pointer = this.pointers.get(ev.pointerId);
        if (!pointer) {
            if (ev.pointerType === "mouse") {
                this.state.hover = Math.round(this.indexAt(x));
            }
            return;
        }
        pointer.x = x;
        const g = this.gesture;
        const span = g.end - g.start;
        if (this.pointers.size >= 2) {
            // pinch: the span shrinks/grows with the distance between the two fingers
            const distance = this.pinchDistance();
            if (g.distance > 10 && distance > 10) {
                const [a, b] = [...this.pointers.values()];
                const mid = (a.x + b.x) / 2;
                const at = g.start + (mid / this.state.width) * span;
                const factor = g.distance / distance;
                this.setWindow(at - (at - g.start) * factor, at + (g.end - at) * factor);
                this.state.period = "";
                g.moved = true;
            }
            return;
        }
        const dx = x - pointer.x0;
        if (Math.abs(dx) > 4) {
            g.moved = true;
            this.state.hover = null;
            const shift = (-dx / this.state.width) * span;
            this.setWindow(g.start + shift, g.end + shift);
            this.state.period = "";
        }
    }

    onPointerUp(ev) {
        const pointer = this.pointers.get(ev.pointerId);
        this.pointers.delete(ev.pointerId);
        if (pointer && this.gesture && !this.gesture.moved && this.pointers.size === 0) {
            // a tap: show (or hide) that day's values
            const i = Math.round(this.indexAt(pointer.x));
            this.state.hover = this.state.hover === i ? null : i;
        }
        if (this.pointers.size) {
            // one finger of a pinch lifted: carry on panning from here
            const [p] = this.pointers.values();
            p.x0 = p.x;
            this.gesture = { start: this.state.start, end: this.state.end, moved: true, distance: 0 };
        }
    }

    onPointerLeave(ev) {
        if (ev.pointerType === "mouse" && !this.pointers.size) {
            this.state.hover = null;
        }
    }

    onWheel(ev) {
        ev.preventDefault();
        this.zoom(ev.deltaY > 0 ? 1.15 : 1 / 1.15, this.localX(ev));
    }

    // ---- what to draw
    get view() {
        const { days, series } = this.props.chart;
        const { start, end, width, hover } = this.state;
        const span = Math.max(end - start, 1e-6);
        const from = Math.max(0, Math.floor(start) - 1);
        const to = Math.min(days.length - 1, Math.ceil(end) + 1);
        const x = (i) => ((i - start) / span) * width;
        let max = 1;
        for (const s of series) {
            for (let i = Math.max(0, Math.floor(start)); i <= Math.min(days.length - 1, Math.ceil(end)); i++) {
                max = Math.max(max, s.values[i]);
            }
        }
        max *= 1.08;
        const y = (v) => PAD_TOP + (HEIGHT - PAD_TOP) * (1 - v / max);

        const lines = series.map((s) => {
            const points = [];
            for (let i = from; i <= to; i++) {
                points.push(`${x(i).toFixed(1)},${y(s.values[i]).toFixed(1)}`);
            }
            // markers of one day on one line are stacked upwards
            const perDay = {};
            const markers = s.markers
                .filter((m) => m.i >= from && m.i <= to)
                .map((m) => {
                    const k = (perDay[m.i] = (perDay[m.i] || 0) + 1) - 1;
                    return {
                        key: `${s.symbol}-${m.kind}-${m.i}-${k}`,
                        x: x(m.i),
                        y: y(s.values[m.i]) - 13 - k * 21,
                        lineY: y(s.values[m.i]),
                        kind: m.kind,
                        color: m.kind === "B" ? UP : DOWN,
                    };
                });
            return { symbol: s.symbol, color: s.color, points: points.join(" "), markers };
        });

        const ticks = 4;
        const xLabels = [];
        for (let t = 0; t < ticks; t++) {
            const i = Math.round(start + (span * (t + 0.5)) / ticks);
            if (days[i]) {
                xLabels.push({ key: t, x: x(i), text: dayLabel(days[i]) });
            }
        }

        let tip = null;
        if (hover !== null && hover >= 0 && hover < days.length) {
            const tx = x(hover);
            tip = {
                x: tx,
                left: tx > width / 2,
                date: dayLabel(days[hover], true),
                rows: series.map((s) => ({
                    symbol: s.symbol,
                    color: s.color,
                    value: money(s.values[hover]),
                    trades: s.markers
                        .filter((m) => m.i === hover)
                        .map((m) => `${m.kind === "B" ? "Buy" : "Sell"} ${m.qty} @ $${m.price.toLocaleString("en-US")}`),
                })),
            };
        }

        return {
            width,
            height: HEIGHT,
            lines,
            grid: [0.25, 0.5, 0.75].map((f) => {
                const v = max * f;
                return { key: f, y: y(v).toFixed(1), label: money(v) };
            }),
            xLabels,
            tip,
            total: tip ? money(series.reduce((sum, s) => sum + s.values[hover], 0)) : "",
        };
    }
}
