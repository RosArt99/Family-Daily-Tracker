/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";


const HEIGHT = 230;          // plot area, px
const PAD_TOP = 26;          // room for the B/S markers above the highest point
const MIN_SPAN = 6;          // can't zoom in closer than a week
const PERIODS = [
    { key: "1m", label: "1M", days: 31 },
    { key: "3m", label: "3M", days: 92 },
    { key: "6m", label: "6M", days: 183 },
    { key: "all", label: _t("All"), days: 0 },
];
const RIGHT_SPACE = 0.12;    // empty space right of the latest day when a period is chosen
const RIGHT_SLACK = 0.5;     // dragging can leave up to half the screen empty on the right
const LEFT_SLACK = 0.1;      // ...and a little on the left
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
        this.state = useState({ width: 340, start: 0, end: 1, hover: null, period: "all" });
        this.pointers = new Map();
        this.setPeriod(PERIODS[PERIODS.length - 1]);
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

    // ---- window (which days are on screen). Like Binance, the chart can be pulled away from
    // the edges: empty space on the right (up to half the screen), a little on the left.
    setWindow(start, end) {
        const last = this.last;
        const span = Math.min(Math.max(end - start, Math.min(MIN_SPAN, last)), last * 1.6);
        start = Math.min(Math.max(start, -span * LEFT_SLACK), last - span * (1 - RIGHT_SLACK));
        this.state.start = start;
        this.state.end = start + span;
    }

    setPeriod(period) {
        this.state.period = period.key;
        this.state.hover = null;
        const last = this.last;
        const days = period.days ? Math.min(period.days, last) : last;
        // the latest day sits a bit in from the right edge, with room to see where it is going
        const span = days / (1 - RIGHT_SPACE);
        this.setWindow(last + span * RIGHT_SPACE - span, last + span * RIGHT_SPACE);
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

    // ---- gestures. The plot takes all touches itself (touch-action: none), so a pinch never
    // turns into a page scroll; a one-finger swipe that is mostly vertical scrolls the page by hand.
    // Gesture distances are measured on the screen (client coordinates): the plot itself moves
    // when the page scrolls, so measuring against it would feed the scroll back into the swipe
    // and make the page shake. Only the x inside the plot (`x`) is used to pick days.
    local(ev) {
        const box = this.rootRef.el.getBoundingClientRect();
        return { x: ev.clientX - box.left, cx: ev.clientX, cy: ev.clientY };
    }

    scroller() {
        return this.rootRef.el.closest(".o_fin_overview");
    }

    startGesture() {
        const pts = [...this.pointers.values()];
        const scroller = this.scroller();
        this.gesture = {
            start: this.state.start,
            end: this.state.end,
            moved: false,
            axis: pts.length >= 2 ? "pinch" : null,
            distance: this.pinchDistance(),
            mid: pts.length >= 2 ? (pts[0].x + pts[1].x) / 2 : 0,
            scrollTop: scroller ? scroller.scrollTop : 0,
        };
        for (const p of pts) {
            p.cx0 = p.cx;
            p.cy0 = p.cy;
        }
    }

    onPointerDown(ev) {
        ev.currentTarget.setPointerCapture(ev.pointerId);
        this.pointers.set(ev.pointerId, this.local(ev));
        this.startGesture();
    }

    pinchDistance() {
        const [a, b] = [...this.pointers.values()];
        return a && b ? Math.hypot(a.cx - b.cx, a.cy - b.cy) : 0;
    }

    onPointerMove(ev) {
        const pos = this.local(ev);
        const pointer = this.pointers.get(ev.pointerId);
        if (!pointer) {
            if (ev.pointerType === "mouse") {
                this.state.hover = Math.round(this.indexAt(pos.x));
            }
            return;
        }
        Object.assign(pointer, pos);
        const g = this.gesture;
        const span = g.end - g.start;

        if (g.axis === "pinch") {
            // the span shrinks/grows with the distance between the fingers, around their middle
            const distance = this.pinchDistance();
            if (g.distance > 20 && distance > 20) {
                const at = g.start + (g.mid / this.state.width) * span;
                const factor = g.distance / distance;
                this.setWindow(at - (at - g.start) * factor, at + (g.end - at) * factor);
                this.state.period = "";
                this.state.hover = null;
                g.moved = true;
            }
            return;
        }

        const dx = pos.cx - pointer.cx0;
        const dy = pos.cy - pointer.cy0;
        if (!g.axis) {
            if (Math.hypot(dx, dy) < 6) {
                return;
            }
            // a mouse drags the chart only (the wheel scrolls the page); a finger can do both
            g.axis = ev.pointerType === "mouse" || Math.abs(dx) >= Math.abs(dy) ? "x" : "y";
            g.moved = true;
            this.state.hover = null;
        }
        if (g.axis === "x") {
            const shift = (-dx / this.state.width) * span;
            this.setWindow(g.start + shift, g.end + shift);
            this.state.period = "";
        } else {
            const scroller = this.scroller();
            if (scroller) {
                scroller.scrollTop = g.scrollTop - dy;
            }
        }
    }

    onPointerUp(ev) {
        const pointer = this.pointers.get(ev.pointerId);
        this.pointers.delete(ev.pointerId);
        if (pointer && this.gesture && !this.gesture.moved && this.pointers.size === 0) {
            // a tap: show (or hide) that day's values
            const i = Math.round(this.indexAt(pointer.x));
            if (i >= 0 && i <= this.last) {
                this.state.hover = this.state.hover === i ? null : i;
            }
        }
        if (this.pointers.size) {
            // one finger of a pinch lifted: carry on panning from here
            this.startGesture();
            this.gesture.moved = true;
            this.gesture.axis = "x";
        }
    }

    onPointerLeave(ev) {
        if (ev.pointerType === "mouse" && !this.pointers.size) {
            this.state.hover = null;
        }
    }

    onWheel(ev) {
        ev.preventDefault();
        if (Math.abs(ev.deltaX) > Math.abs(ev.deltaY)) {
            // trackpad sideways swipe: move along time
            const { start, end, width } = this.state;
            const shift = (ev.deltaX / width) * (end - start);
            this.setWindow(start + shift, end + shift);
            this.state.period = "";
            return;
        }
        this.zoom(ev.deltaY > 0 ? 1.15 : 1 / 1.15, this.local(ev).x);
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
                        .map((m) => `${m.kind === "B" ? _t("Buy") : _t("Sell")} ${m.qty} @ $${m.price.toLocaleString("en-US")}`),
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
