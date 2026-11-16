// Synthetic Power BI host for the Now vs Then test harness. Runs in the page, next to the
// compiled bundle (window.ReviewVisual.Visual). This file never reaches the .pbiviz package.
const NVT_HARNESS_SENTINEL = "NVT_HARNESS_SENTINEL_9f3c";

(function () {
    const TAGS = {
        '@@undef': undefined, '@@Inf': Infinity, '@@-Inf': -Infinity, '@@NaN': NaN,
        '@@MAX': Number.MAX_VALUE, '@@-MAX': -Number.MAX_VALUE, '@@false': false, '@@true': true,
    };
    // JSON cannot carry undefined / Infinity / NaN / booleans-as-measure-values: decode tagged strings.
    const decode = value => (typeof value === 'string' && Object.prototype.hasOwnProperty.call(TAGS, value)) ? TAGS[value] : value;

    // Measure roles in the order capabilities.json binds them.
    const MEASURES = [
        ['nowValue', 'now', 'numeric'], ['thenValue', 'then', 'numeric'], ['format', 'format', 'text'],
        ['direction', 'direction', 'text'], ['sortOrder', 'sortOrder', 'numeric'],
        ['targetRangeLow', 'low', 'numeric'], ['targetRangeHigh', 'high', 'numeric'],
    ];

    // rows: [{category, now, then, sortOrder?, direction?, format?, low?, high?}] -> categorical dataView.
    // A measure column exists only when some row carries its key (the roles are optional).
    // instanceObjects (optional): per-category objects, the wildcard-selector rule path (categories[0].objects[i]).
    function buildDataView(rows, objects, segment, instanceObjects) {
        const categorySource = { displayName: 'Category', queryName: 't.category', roles: { category: true }, type: { text: true } };
        const categories = [{ source: categorySource, values: rows.map(r => r.category), identity: rows.map((r, i) => ({ index: i })) }];
        if (instanceObjects) categories[0].objects = instanceObjects;
        const columns = [categorySource];
        const values = [];
        for (const [role, key, kind] of MEASURES) {
            if (!rows.some(r => Object.prototype.hasOwnProperty.call(r, key))) continue;
            const source = {
                displayName: role, queryName: `t.${role}`, roles: { [role]: true },
                type: kind === 'text' ? { text: true } : { numeric: true },
                format: kind === 'text' ? undefined : '#,0', isMeasure: true,
            };
            columns.push(source);
            values.push({ source, values: rows.map(r => decode(r[key] === undefined && !Object.prototype.hasOwnProperty.call(r, key) ? null : r[key])) });
        }
        values.grouped = () => [{ values }];
        return { metadata: Object.assign({ columns, objects: objects || {} }, segment ? { segment: {} } : {}), categorical: { categories, values } };
    }

    function makeHost(config, receipts) {
        const constant = !!config.constantIdentity;
        const makeIdentity = index => ({
            index,
            getKey: () => constant ? 'row0' : `cat:${index}`,
            equals: o => !!o && (constant ? true : o.getKey() === `cat:${index}`),
            includes: o => !!o && o.getKey() === (constant ? 'row0' : `cat:${index}`),
            hasIdentity: () => true,
            getSelector: () => ({ data: [{ index }] }),
            getSelectorsByColumn: () => ({}),
        });
        // The builder records the category index handed to withCategory: a constant identity
        // would let every identity assertion pass vacuously (reproducer trap), so this one
        // encodes the index; the constantIdentity flag exists only for the negative control.
        const makeBuilder = () => {
            let index = -1;
            const builder = {
                withTable: () => builder, withMeasure: () => builder, withSeries: () => builder,
                withCategory: (column, i) => { index = i; return builder; },
                createSelectionId: () => makeIdentity(index),
            };
            return builder;
        };
        const selection = {
            select: (id, multi) => { receipts.selectCalls.push({ key: id && id.getKey ? id.getKey() : null, multi: !!multi }); return Promise.resolve([]); },
            clear: () => Promise.resolve([]), getSelectionIds: () => [],
            showContextMenu: (id) => { receipts.contextMenus.push({ key: id && id.getKey ? id.getKey() : null }); return Promise.resolve(); },
            registerOnSelectCallback: () => {}, hasSelection: () => false,
        };
        const hc = !!config.highContrast;
        const page = config.pageBackground || '#ffffff';
        const host = {
            colorPalette: {
                isHighContrast: hc,
                foreground: { value: hc ? '#ffffff' : (config.paletteForeground || '#14141f') },
                background: { value: hc ? '#000000' : page },
                hyperlink: { value: '#ffff00' }, foregroundSelected: { value: '#ffff00' },
                getColor: () => ({ value: '#0078d4' }),
            },
            locale: 'en-US', allowInteractions: true,
            createSelectionIdBuilder: makeBuilder,
            createSelectionManager: () => selection,
            // The mock localisation returns the KEY unless config.strings supplies the real resjson text.
            createLocalizationManager: () => ({ getDisplayName: key => (config.strings && config.strings[key] !== undefined) ? config.strings[key] : key }),
            tooltipService: {
                show: args => receipts.tooltipShows.push({
                    items: (args.dataItems || []).map(d => [d.displayName, d.value]),
                    keys: (args.identities || []).map(i => i.getKey()),
                }),
                hide: () => {}, move: () => {}, enabled: () => true,
            },
            eventService: {
                renderingStarted: () => { receipts.started++; },
                renderingFinished: () => { receipts.finished++; },
                renderingFailed: (...args) => { receipts.failed.push(args.map(v => String(v))); },
            },
            persistProperties: () => { receipts.persistCalls++; }, applyJsonFilter: () => {}, launchUrl: () => {},
        };
        let resolveLicence;
        receipts.licence = new Promise(resolve => { resolveLicence = resolve; });
        host.licenseManager = {
            getAvailableServicePlans: () => Promise.resolve({
                isLicenseInfoAvailable: true, isLicenseUnsupportedEnv: false,
                plans: [{ state: 1, spIdentifier: 'review-plan' }],
            }).then(plans => { setTimeout(resolveLicence, 0); return plans; }),
            notifyLicenseRequired: () => Promise.resolve(true),
            clearLicenseNotification: () => Promise.resolve(),
        };
        return host;
    }

    const instances = {};

    // config: {width, height, pageBackground, highContrast, objects, rows, constantIdentity}
    function mountVisual(config, hostId = 'host') {
        let root = document.getElementById(hostId);
        if (!root) {
            root = document.createElement('div');
            root.id = hostId;
            document.body.appendChild(root);
        }
        root.style.width = `${config.width || 480}px`;
        root.style.height = `${config.height || 260}px`;
        document.body.style.background = config.pageBackground || '#ffffff';
        const receipts = { failed: [], started: 0, finished: 0, selectCalls: [], tooltipShows: [], contextMenus: [], persistCalls: 0 };
        const host = makeHost(config, receipts);
        const visual = new window.ReviewVisual.Visual({ element: root, host });
        const inst = { root, receipts, visual, config, host };
        instances[hostId] = inst;
        inst.options = {
            type: 2, viewport: { width: config.width || 480, height: config.height || 260 },
            dataViews: [buildDataView(config.rows, config.objects, config.segment, config.instanceObjects)],
        };
        visual.update(inst.options);
        return true;
    }

    // Re-run update() with changed data / objects / size on a mounted instance.
    function updateVisual(hostId, change = {}) {
        const inst = instances[hostId];
        const config = Object.assign(inst.config, change);
        inst.root.style.width = `${config.width}px`;
        inst.root.style.height = `${config.height}px`;
        inst.options = {
            type: 2, viewport: { width: config.width, height: config.height },
            dataViews: [buildDataView(config.rows, config.objects, config.segment, config.instanceObjects)],
        };
        inst.visual.update(inst.options);
    }

    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
    // Settle rule: licence resolved, no running animations, two frames, 150 ms.
    async function settle(hostId = 'host') {
        const inst = instances[hostId];
        await inst.receipts.licence;
        await new Promise(r => setTimeout(r, 20));
        const deadline = Date.now() + 4000;
        while (document.getAnimations().length > 0 && Date.now() < deadline) await new Promise(r => setTimeout(r, 25));
        await frame(); await frame();
        await new Promise(r => setTimeout(r, 150));
        return true;
    }

    function formattingDescriptors(hostId = 'host') {
        const inst = instances[hostId];
        const found = [];
        let error = null;
        const visit = value => {
            if (!value || typeof value !== 'object') return;
            if (value.descriptor && value.descriptor.objectName && value.descriptor.propertyName) {
                found.push({ object: value.descriptor.objectName, property: value.descriptor.propertyName, value: value.value });
            }
            for (const child of Object.values(value)) if (child && typeof child === 'object') visit(child);
        };
        try { visit(inst.visual.getFormattingModel()); } catch (e) { error = String(e); }
        return { found, error };
    }

    function contentHeight(hostId = 'host') {
        const inst = instances[hostId];
        const svg = inst.root.querySelector('svg.now-vs-then-svg');
        const title = inst.root.querySelector('.now-vs-then-title');
        return Math.ceil((svg ? Number(svg.getAttribute('height')) || 0 : 0) + (title && title.style.display !== 'none' ? title.offsetHeight : 0));
    }

    window.NVT = { buildDataView, mountVisual, updateVisual, settle, formattingDescriptors, contentHeight, instances, decode, sentinel: NVT_HARNESS_SENTINEL };
})();
