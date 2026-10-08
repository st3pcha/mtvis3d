// «2D срезы»: size the section figure to the section's proportions.
//
// The server keeps the km scale fixed (xaxis.scaleanchor = "y", scaleratio =
// 1 / vertical exaggeration, constrain = "domain"). In a panel-sized figure that
// leaves empty space below a long section or right of a deep one, and the
// colorbar (a fraction of the plot area) runs past the section. Here, after each
// draw, the figure box becomes section + margins: as large as fits the panel, or
// with the section height from layout.meta.sliceFit.plotHeight. The PNG export
// (modebar) takes the figure size, so it is tight as well.
(function () {
    "use strict";

    var GRAPH_ID = "profile-heatmap-graph";
    var PANEL_ID = "slice-tab-container-left";
    var MIN_PLOT_PX = 60;
    // Automargin may move the margins after a resize: allow a few refits.
    var MAX_STEPS = 4;

    function panelSize() {
        var panel = document.getElementById(PANEL_ID);
        if (!panel) return null;
        var style = getComputedStyle(panel);
        var width = panel.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        var height = panel.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
        // A hidden tab has a 0 x 0 panel.
        return width > 50 && height > 50 ? { width: width - 1, height: height - 1 } : null;
    }

    // Target CSS size of the graph box, or null when it cannot be computed yet.
    function targetSize(gd) {
        var full = gd._fullLayout;
        if (!full || !full._size || !full.xaxis || !full.yaxis) return null;
        var meta = (gd.layout && gd.layout.meta) || {};
        var fit = meta.sliceFit;
        if (!fit) return null;
        var fixedHeight = fit.plotHeight > 0 ? fit.plotHeight : null;
        var xaxis = full.xaxis;
        var yaxis = full.yaxis;
        // Everything outside the plot area: ticks, titles, colorbar, header.
        var marginWidth = full.width - full._size.w;
        var marginHeight = full.height - full._size.h;

        // Stretched section (empty exaggeration field): fill the panel width.
        if (xaxis.scaleanchor !== "y") {
            return {
                width: "100%",
                height: fixedHeight ? Math.floor(fixedHeight + marginHeight) + "px" : "100%",
            };
        }

        var spanX = Math.abs(xaxis.range[1] - xaxis.range[0]);
        var spanY = Math.abs(yaxis.range[1] - yaxis.range[0]);
        if (!(spanX > 0 && spanY > 0)) return null;
        // Plot height / plot width at the fixed km scale.
        var ratio = spanY / (spanX * (xaxis.scaleratio || 1));

        var plotWidth;
        if (fixedHeight) {
            // Same height for every profile: one km scale, the width follows the length.
            plotWidth = fixedHeight / ratio;
        } else {
            var panel = panelSize();
            if (!panel) return null;
            plotWidth = Math.min(panel.width - marginWidth, (panel.height - marginHeight) / ratio);
        }
        plotWidth = Math.max(plotWidth, MIN_PLOT_PX);
        var plotHeight = Math.max(plotWidth * ratio, MIN_PLOT_PX);
        return {
            width: Math.floor(plotWidth + marginWidth) + "px",
            height: Math.floor(plotHeight + marginHeight) + "px",
        };
    }

    function fit(gd) {
        var wrapper = document.getElementById(GRAPH_ID);
        if (!wrapper || !wrapper.contains(gd)) return;
        var target = targetSize(gd);
        if (!target) return;
        var style = wrapper.style;
        if (style.width === target.width && style.height === target.height) return;

        var now = Date.now();
        if (now - (gd._sliceFitTime || 0) > 1500) gd._sliceFitSteps = 0;
        if ((gd._sliceFitSteps || 0) >= MAX_STEPS) return;
        gd._sliceFitSteps = (gd._sliceFitSteps || 0) + 1;
        gd._sliceFitTime = now;

        style.width = target.width;
        style.height = target.height;
        // dcc.Graph also resizes on its own observer; this makes it certain.
        window.requestAnimationFrame(function () {
            if (window.Plotly && document.body.contains(gd)) {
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
            gd._sliceFitSteps = 0;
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
