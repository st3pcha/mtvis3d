(() => {
    function visit(node, present) {
        if (Array.isArray(node)) {
            node.forEach(child => visit(child, present));
        } else if (node?.namespace && node.props) {
            present(node.props);
            Object.values(node.props).forEach(value => visit(value, present));
        }
    }

    function presentText(target, source, language) {
        const pair = source?.["data-i18n-presentation"]?.[language];
        if (pair && pair[0] != null) {
            [target.children, target.title] = pair;
        }
    }

    function presentFigure(figure, language) {
        for (const binding of figure?.layout?.meta?.slice_text_bindings || []) {
            const text = binding.presentation?.[language];
            if (text === undefined) continue;
            const parent = binding.path.slice(0, -1).reduce((obj, key) => obj?.[key], figure);
            if (parent) parent[binding.path.at(-1)] = text;
        }
    }

    window.mtvisLocalization = {
        prepareLayout(layout, labels) {
            // Dash 4.1 runs layout_post before its own persistence pass. Read
            // the same saved edit here without changing the selector's default.
            let saved;
            try {
                saved = JSON.parse(window.localStorage.getItem("_dash_persistence.ui-language.value.true"));
            } catch {
                return;
            }
            if (!Array.isArray(saved) || saved[0] !== "en" || saved[1] !== "ru") return;
            visit(layout, props => {
                Object.assign(props, labels[props.id]);
                presentText(props, props, "en");
            });
        },

        prepareResponse(response, containers) {
            const getLayout = window.dash_component_api.getLayout;
            const language = getLayout("ui-language")?.props?.value === "en" ? "en" : "ru";
            for (const id of containers) {
                visit(response?.[id]?.children, props => {
                    presentText(props, props, language);
                    presentFigure(props.figure, language);
                });
            }
            presentFigure(response?.["profile-selection-graph"]?.figure, language);
            for (const [id, props] of Object.entries(response || {})) {
                if (id.startsWith('{"target":') && id.endsWith(',"type":"vis-dynamic-text"}')) {
                    presentText(props, getLayout(JSON.parse(id))?.props, language);
                }
            }
        },
    };
})();
