// «Набл./мод. данные»: phase axis ticks with «angle-friendly» steps on zoom.
//
// The server sets the first step (sections_plotting._angle_tick_step) and lists
// the phase axes in layout.meta.angle_axes. A fixed dtick would not follow a
// zoom: too few ticks when zoomed in, overlapping ones when zoomed out. Here,
// after a zoom, pan or autoscale of such an axis, the step is chosen again by
// the same rule from the new range.
(function () {
    "use strict";

    var STEPS = [5, 10, 15, 30, 45, 60, 90, 180];

    // The smallest step giving no more ticks than Plotly's budget for a y axis,
    // clamp(px / 40, 4, 9) + 1; null below 5° (Plotly's own ticks).
    function angleStep(span, axisPx) {
        if (!(span > 0) || !(axisPx > 0)) return null;
        var rough = span / (Math.min(Math.max(axisPx / 40, 4), 9) + 1);
        if (rough < STEPS[0]) return null;
        for (var i = 0; i < STEPS.length; i++) {
            if (STEPS[i] >= rough) return STEPS[i];
        }
        return 180 * Math.ceil(rough / 180);
    }

    function refit(gd, event) {
        var meta = gd.layout && gd.layout.meta;
        var axes = (meta && meta.angle_axes) || [];
        var update = {};
        var changed = false;
        axes.forEach(function (name) {
            var touched = Object.keys(event || {}).some(function (key) {
                return key.indexOf(name + ".range") === 0 || key === name + ".autorange";
            });
            var axis = gd._fullLayout && gd._fullLayout[name];
            if (!touched || !axis || !axis.range) return;
            var step = angleStep(Math.abs(axis.range[1] - axis.range[0]), axis._length);
            var current = axis.tickmode === "linear" ? axis.dtick : null;
            if (step === current) return;
            update[name + ".tickmode"] = step ? "linear" : "auto";
            update[name + ".tick0"] = 0;
            update[name + ".dtick"] = step;
            changed = true;
        });
        // The update has no range keys, so it does not trigger another refit.
        if (changed) window.Plotly.relayout(gd, update).catch(function () {});
    }

    function scan() {
        var graphs = document.querySelectorAll(".js-plotly-plot");
        for (var i = 0; i < graphs.length; i++) {
            var gd = graphs[i];
            if (gd._angleTicksBound || typeof gd.on !== "function") continue;
            gd._angleTicksBound = true;
            gd.on("plotly_relayout", refit.bind(null, gd));
        }
    }

    function start() {
        new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
        scan();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
})();
