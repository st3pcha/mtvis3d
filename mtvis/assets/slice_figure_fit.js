// «2D срезы»: size the section figure to the section's proportions.
//
// The server keeps the km scale fixed (xaxis.scaleanchor = "y", scaleratio =
// 1 / vertical exaggeration, constrain = "domain"). In a panel-sized figure that
// leaves empty space below a long section or right of a deep one. Here, after
// each draw, the figure box becomes section + margins: as large as fits the
// panel, or with the section height from layout.meta.sliceFit.plotHeight. The
// PNG export (modebar) takes the figure size, so it is tight as well.
//
// The section stays at least MIN_SECTION_PX on each side: a too flat or too
// narrow section is drawn with another stretch, and the note under the build
// button says which. The colorbar length (pixels, see sections_plotting.py) is
// «Длина шкалы, %» of the section side, kept within BAR_MIN_PX..BAR_MAX_PX; a
// short bar shows fewer labels and moves the legend above the section.
(function () {
    "use strict";

    var GRAPH_ID = "profile-heatmap-graph";
    var PANEL_ID = "slice-tab-container-left";
    var NOTE_ID = "slice-fit-note";
    var MIN_SECTION_PX = 80;
    var BAR_MIN_PX = 80;
    var BAR_MAX_PX = 600;
    // Automargin may move the margins after a resize: refit while the target
    // changes. From a narrow to a flat section Plotly first squeezes the plot to
    // 64 px and shrinks the margins, then each refit gains only ~16 px.
    var MAX_STEPS = 10;

    function panelSize() {
        var panel = document.getElementById(PANEL_ID);
        if (!panel) return null;
        var style = getComputedStyle(panel);
        var width = panel.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        var height = panel.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
        // A hidden tab has a 0 x 0 panel.
        return width > 50 && height > 50 ? { width: width - 1, height: height - 1 } : null;
    }

    // Colorbar length; with the bar right of the section also the legend place:
    // under the section's top edge, or above it (in the top margin) when the
    // centred bar would reach the legend (a short section or a long bar).
    function colorbarTarget(gd, fit, plotWidth, plotHeight) {
        var full = gd._fullLayout;
        var horizontal = gd._fullData[0].colorbar.orientation === "h";
        var length = Math.round(((fit.colorbarLength || 60) / 100) * (horizontal ? plotWidth : plotHeight));
        var len = Math.min(Math.max(length, BAR_MIN_PX), BAR_MAX_PX);
        if (horizontal) return { len: len, legendAnchor: null };
        var legendHeight = full.showlegend && full.legend ? full.legend._height || 0 : 0;
        return { len: len, legendAnchor: (plotHeight - len) / 2 >= legendHeight ? "top" : "bottom" };
    }

    // Indices of the colorbar labels that fit a bar of `len` px: the first, the
    // last and those between that stay one label height (width when on top)
    // apart. Plotly does not thin array ticks: on a short bar they overlapped.
    function fittingTicks(gd, all, len) {
        var trace = gd._fullData[0];
        var bar = trace.colorbar;
        var tickSize = (bar.tickfont && bar.tickfont.size) || 12;
        var pitch;
        var room;
        if (bar.orientation === "h") {
            var chars = Math.max.apply(null, all.text.map(function (text) { return String(text).length; }));
            pitch = (0.6 * chars + 1) * tickSize;
            room = len - 2 * bar.xpad;
        } else {
            var titleSize = (bar.title && bar.title.font && bar.title.font.size) || 14;
            pitch = 1.3 * tickSize;
            room = len - 2 * bar.ypad - 1.5 * titleSize;
        }
        var scale = room / (trace.zmax - trace.zmin);
        var kept = [0];
        for (var i = 1; i < all.vals.length; i++) {
            if ((all.vals[i] - all.vals[kept[kept.length - 1]]) * scale >= pitch) kept.push(i);
        }
        var last = all.vals.length - 1;
        if (kept[kept.length - 1] !== last) {
            if (kept.length > 1) kept.pop();
            kept.push(last);
        }
        return kept;
    }

    function stretchNote(flat, drawn, requested) {
        return {
            key: flat ? "slice.fit_flat" : "slice.fit_narrow",
            params: {drawn: Number(drawn.toPrecision(2)), requested, minimum: MIN_SECTION_PX},
        };
    }

    // Target box size, colorbar, drawn scaleratio (null = keep) and note,
    // or null when they cannot be computed yet.
    function targetSize(gd) {
        var full = gd._fullLayout;
        if (!full || !full._size || !full.xaxis || !full.yaxis) return null;
        var meta = (gd.layout && gd.layout.meta) || {};
        var fit = meta.sliceFit;
        if (!fit) return null;
        var fixedHeight = fit.plotHeight > 0 ? fit.plotHeight : null;
        var xaxis = full.xaxis;
        var yaxis = full.yaxis;
        var trace = gd._fullData && gd._fullData[0];
        if (!trace || !trace.colorbar) return null;
        // Everything outside the plot area: ticks, titles, colorbar, header.
        var marginWidth = full.width - full._size.w;
        var marginHeight = full.height - full._size.h;
        var panel = panelSize();

        // Stretched section (empty exaggeration field): fill the panel width.
        if (xaxis.scaleanchor !== "y") {
            var fillWidth = panel ? panel.width - marginWidth : full._size.w;
            var fillHeight = fixedHeight || (panel ? panel.height - marginHeight : full._size.h);
            return {
                width: "100%",
                height: fixedHeight ? Math.floor(fixedHeight + marginHeight) + "px" : "100%",
                colorbar: colorbarTarget(gd, fit, fillWidth, fillHeight),
                scaleratio: null,
                note: "",
            };
        }

        var spanX = Math.abs(xaxis.range[1] - xaxis.range[0]);
        var spanY = Math.abs(yaxis.range[1] - yaxis.range[0]);
        var requested = fit.stretch > 0 ? fit.stretch : 1 / (xaxis.scaleratio || 1);
        if (!(spanX > 0 && spanY > 0)) return null;
        // Plot height / plot width at the requested stretch.
        var ratio = (spanY * requested) / spanX;

        var plotWidth;
        var plotHeight;
        if (fixedHeight) {
            // Same height for every profile: one km scale, the width follows the length.
            plotHeight = fixedHeight;
            plotWidth = fixedHeight / ratio;
        } else {
            if (!panel) return null;
            plotWidth = Math.min(panel.width - marginWidth, (panel.height - marginHeight) / ratio);
            plotHeight = plotWidth * ratio;
        }
        // Not a strip: the other side stays, the stretch drawn changes.
        var flat = plotHeight < MIN_SECTION_PX;
        var narrow = plotWidth < MIN_SECTION_PX;
        plotWidth = Math.floor(Math.max(plotWidth, MIN_SECTION_PX));
        plotHeight = Math.floor(Math.max(plotHeight, MIN_SECTION_PX));
        var drawn = (requested * plotHeight) / (plotWidth * ratio);
        return {
            width: plotWidth + marginWidth + "px",
            height: plotHeight + marginHeight + "px",
            colorbar: colorbarTarget(gd, fit, plotWidth, plotHeight),
            scaleratio: flat || narrow ? 1 / drawn : 1 / requested,
            note: flat || narrow ? stretchNote(flat, drawn, requested) : "",
        };
    }

    var noteSource = null;
    function renderNote() {
        var note = document.getElementById(NOTE_ID);
        var text = noteSource ? window.mtvisLocalization.formatClientMessage(noteSource) : "";
        // Only on change: writing the text is a DOM mutation, and scan() runs on those.
        if (!note || note.textContent === text) return;
        note.textContent = text;
        note.style.display = text ? "" : "none";
    }

    function showNote(source) {
        noteSource = source;
        renderNote();
    }

    window.mtvisRefreshSliceFitNote = renderNote;

    function fit(gd) {
        var wrapper = document.getElementById(GRAPH_ID);
        if (!wrapper || !wrapper.contains(gd)) return;
        var target = targetSize(gd);
        if (!target) return;
        showNote(target.note);

        var traceUpdate = {};
        var layoutUpdate = {};
        var bar = gd.data[0].colorbar || {};
        if (bar.len !== target.colorbar.len) traceUpdate["colorbar.len"] = [target.colorbar.len];
        // The server's full label set, kept on the trace (a new figure brings its own).
        if (!bar._sliceFitTicks && bar.tickvals && bar.ticktext) {
            bar._sliceFitTicks = { vals: bar.tickvals.slice(), text: bar.ticktext.slice() };
        }
        var ticks = bar._sliceFitTicks;
        if (ticks && ticks.vals.length > 2) {
            var kept = fittingTicks(gd, ticks, target.colorbar.len);
            var vals = kept.map(function (i) { return ticks.vals[i]; });
            if (String(vals) !== String(bar.tickvals)) {
                traceUpdate["colorbar.tickvals"] = [vals];
                traceUpdate["colorbar.ticktext"] = [kept.map(function (i) { return ticks.text[i]; })];
            }
        }
        var legend = gd.layout.legend || {};
        if (target.colorbar.legendAnchor && legend.yanchor !== target.colorbar.legendAnchor) {
            layoutUpdate["legend.yanchor"] = target.colorbar.legendAnchor;
        }
        var scaleratio = gd.layout.xaxis && gd.layout.xaxis.scaleratio;
        if (target.scaleratio && !(Math.abs(scaleratio - target.scaleratio) <= 1e-3 * target.scaleratio)) {
            layoutUpdate["xaxis.scaleratio"] = target.scaleratio;
        }
        var restyle = Object.keys(traceUpdate).length + Object.keys(layoutUpdate).length > 0;
        var style = wrapper.style;
        if (style.width === target.width && style.height === target.height && !restyle) return;

        // A target seen before in this burst = oscillation: stop there.
        var key = [target.width, target.height, target.colorbar.len, target.colorbar.legendAnchor,
            target.scaleratio && target.scaleratio.toFixed(4)].join(" ");
        var now = Date.now();
        if (now - (gd._sliceFitTime || 0) > 1500 || gd._sliceFitTrace !== gd.data[0]) {
            gd._sliceFitSeen = [];
            gd._sliceFitTrace = gd.data[0];
        }
        if (gd._sliceFitSeen.length >= MAX_STEPS || gd._sliceFitSeen.indexOf(key) >= 0) return;
        gd._sliceFitSeen.push(key);
        gd._sliceFitTime = now;

        style.width = target.width;
        style.height = target.height;
        // dcc.Graph also resizes on its own observer; this makes it certain.
        window.requestAnimationFrame(function () {
            if (!window.Plotly || !document.body.contains(gd)) return;
            if (restyle) {
                // Plots.resize is relayout({autosize: true}): same, plus bar and stretch, one draw.
                layoutUpdate.autosize = true;
                window.Plotly.update(gd, traceUpdate, layoutUpdate).catch(function () {});
            } else {
                window.Plotly.Plots.resize(gd).catch(function () {});
            }
        });
    }

    function currentGraph() {
        var wrapper = document.getElementById(GRAPH_ID);
        return wrapper ? wrapper.querySelector(".js-plotly-plot") : null;
    }

    var observedPanel = null;
    var panelObserver = new ResizeObserver(function () {
        var gd = currentGraph();
        if (gd) {
            gd._sliceFitSeen = [];
            fit(gd);
        }
    });

    function scan() {
        var panel = document.getElementById(PANEL_ID);
        if (panel && panel !== observedPanel) {
            panelObserver.disconnect();
            panelObserver.observe(panel);
            observedPanel = panel;
        }
        var gd = currentGraph();
        if (!gd) showNote("");
        if (!gd || gd._sliceFitBound || typeof gd.on !== "function") return;
        gd._sliceFitBound = true;
        gd.on("plotly_afterplot", function () {
            fit(gd);
        });
        window.requestAnimationFrame(function () {
            fit(gd);
        });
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
