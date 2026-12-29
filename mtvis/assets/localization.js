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

    function* figureTextChanges(figure, language) {
        for (const binding of figure?.layout?.meta?.slice_text_bindings || []) {
            const text = binding.presentation?.[language];
            if (text === undefined) continue;
            const parent = binding.path.slice(0, -1).reduce((obj, key) => obj?.[key], figure);
            const key = binding.path.at(-1);
            if (!parent || parent[key] === text) continue;
            if (Array.isArray(text) && parent[key]?.length === text.length &&
                text.every((part, i) => part === parent[key][i])) continue;
            yield {path: binding.path, parent, key, text};
        }
    }

    function presentFigure(figure, language) {
        for (const {parent, key, text} of figureTextChanges(figure, language)) parent[key] = text;
    }

    const curveGraph = "observed-curves-graph";
    const sectionGraphs = ["profile-selection-graph", "profile-heatmap-graph", "pseudo-section-graph"];
    const curveOptionMessages = "observed-curves-station-option-messages";
    const curveSelectors = ["observed-curves-station-select", "observed-curves-station-multiselect"];
    const plotlyLocale = language => language === "en" ? "en-US" : "ru";
    const assignment = (location, value) => ({operation: "Assign", location, params: {value}});
    const patch = operations => ({__dash_patch_update: "__dash_patch_update", operations});
    let clientMessages = {};

    // First launch only: Russian browsers start in Russian, all others in English.
    function browserLanguage() {
        return /^ru\b/i.test(window.navigator?.language || "") ? "ru" : "en";
    }

    function currentLanguage(getLayout) {
        return getLayout("ui-language")?.props?.value === "en" ? "en" : "ru";
    }

    function updateGraphText(graph, language) {
        if (!graph?.figure) return;
        const props = {};
        const operations = Array.from(figureTextChanges(graph.figure, language),
            ({path, text}) => assignment(path, text));
        if (operations.length) props.figure = patch(operations);
        const locale = plotlyLocale(language);
        if (graph.config && graph.config.locale !== locale) {
            props.config = patch([assignment(["locale"], locale)]);
        }
        if (Object.keys(props).length) window.dash_clientside.set_props(graph.id, props);
    }

    function* optionLabelChanges(options, messages, language) {
        for (const [index, option] of (options || []).entries()) {
            const label = messages?.[option.value]?.[language];
            if (label !== undefined && label !== option.label) yield [index, label];
        }
    }

    window.mtvisLocalization = {
        prepareLayout(layout, labels, directGraphs = [], messages = {}) {
            clientMessages = messages;
            // Dash runs layout_post before its own persistence pass and stores an
            // edit as [chosen, initial]. It restores the choice only when the
            // selector starts from the same initial value, so put that value back.
            let saved;
            try {
                saved = JSON.parse(window.localStorage.getItem("_dash_persistence.ui-language.value.true"));
            } catch { /* unreadable storage: treat as a first launch */ }
            const isLanguage = value => value === "ru" || value === "en";
            const [language, initial] = Array.isArray(saved) && saved.length === 2 && saved.every(isLanguage)
                ? saved : [browserLanguage(), browserLanguage()];
            if (typeof document !== "undefined") document.documentElement.lang = language;
            visit(layout, props => {
                if (props.id === "ui-language") props.value = initial;
                if (language === "ru") return;
                Object.assign(props, labels[props.id]);
                presentText(props, props, "en");
                if (directGraphs.includes(props.id)) {
                    presentFigure(props.figure, "en");
                    if (props.config) props.config.locale = plotlyLocale("en");
                }
            });
        },

        prepareResponse(response, containers, directGraphs = []) {
            const getLayout = window.dash_component_api.getLayout;
            const language = currentLanguage(getLayout);
            for (const id of containers) {
                visit(response?.[id]?.children, props => {
                    presentText(props, props, language);
                    presentFigure(props.figure, language);
                    if ((props.id === curveGraph || sectionGraphs.includes(props.id)) && props.config) {
                        props.config.locale = plotlyLocale(language);
                    }
                });
            }
            const messages = response?.[curveOptionMessages]?.data;
            for (const id of curveSelectors) {
                const options = response?.[id]?.data;
                for (const [index, label] of optionLabelChanges(options, messages, language)) {
                    options[index].label = label;
                }
            }
            presentFigure(response?.["profile-selection-graph"]?.figure, language);
            for (const id of directGraphs) presentFigure(response?.[id]?.figure, language);
            for (const [id, props] of Object.entries(response || {})) {
                if (id.startsWith('{"target":') && id.endsWith(',"type":"vis-dynamic-text"}')) {
                    presentText(props, getLayout(JSON.parse(id))?.props, language);
                }
            }
        },

        updateDirectFigures(graphIds) {
            const getLayout = window.dash_component_api.getLayout;
            const language = currentLanguage(getLayout);
            for (const id of graphIds) updateGraphText(getLayout(id)?.props, language);
        },

        formatClientMessage(source, locale = currentLanguage(window.dash_component_api.getLayout)) {
            const template = (clientMessages[locale] || clientMessages.ru)?.[source?.key] || "";
            return template.replace(/\{(\w+)\}/g, (_, field) => String(source.params[field]));
        },

        updateSectionChrome() {
            if (typeof document === "undefined") return;
            const getLayout = window.dash_component_api.getLayout;
            const language = currentLanguage(getLayout);
            document.documentElement.lang = language;
            const locale = plotlyLocale(language);
            for (const id of sectionGraphs) {
                if (!document.getElementById(id)) continue;
                const config = getLayout(id)?.props?.config;
                if (config && config.locale !== locale) {
                    window.dash_clientside.set_props(id, {config: patch([assignment(["locale"], locale)])});
                }
            }
            window.mtvisRefreshSliceFitNote?.();
        },

        updateNrmsFigures(graphIds) {
            const getLayout = window.dash_component_api.getLayout;
            const language = currentLanguage(getLayout);
            for (const child of getLayout("nrms-rms-figures")?.props?.children || []) {
                if (graphIds.includes(child?.props?.id)) updateGraphText(child.props, language);
            }
        },

        updateObservedCurves() {
            // Resolve the figure at application time. Nothing is queued against
            // the previous graph if a build or a station-label patch arrives.
            const getLayout = window.dash_component_api.getLayout;
            const setProps = window.dash_clientside.set_props;
            const language = currentLanguage(getLayout);
            const section = getLayout("observed-curves-section")?.props?.children?.props?.children;
            const graph = Array.isArray(section) && section.find(node => node?.props?.id === curveGraph)?.props;
            updateGraphText(graph, language);
            const messages = getLayout(curveOptionMessages)?.props?.data;
            if (!messages || !Object.keys(messages).length) return;
            for (const id of curveSelectors) {
                const options = getLayout(id)?.props?.data;
                const operations = Array.from(optionLabelChanges(options, messages, language),
                    ([index, label]) => assignment([index, "label"], label));
                if (operations.length) setProps(id, {data: patch(operations)});
            }
        },
    };
})();
