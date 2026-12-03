const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");


const context = {
    console,
    setInterval() {},
    fetch() {
        return new Promise(() => {});
    },
    localStorage: {
        getItem() {
            return null;
        },
        setItem() {},
    },
    document: {
        getElementById() {
            return null;
        },
        querySelectorAll() {
            return [];
        },
    },
    window: {
        addEventListener() {},
    },
};


vm.createContext(context);

for (const name of ["tx_health.js", "dashboard.js"]) {
    vm.runInContext(
        fs.readFileSync(
            path.join(__dirname, `../static/${name}`),
            "utf8"
        ),
        context
    );
}


context.alertConfigFixture = {
    ploam: {
        operational_state: 51,
    },
    quality: {
        rx_power: {
            poor_low: -27,
            poor_high: -8,
            fair_low: -24,
            great_low: -20,
            great_high: -14,
        },
        tx_power: {
            profile: "legacy",
            operating_min: null,
            operating_max: null,
            low_alarm: 1,
            low_warning: 2,
            high_warning: 7,
            high_alarm: 8,
            cosmetic_great_low: 4,
            cosmetic_great_high: 5,
        },
        thermal: {
            warm: 75,
            hot: 85,
        },
    },
};

context.coreFixture = {
    online: true,
    metrics: {
        ploam_state: 51,
        rx_power_dBm: -15.9,
        tx_power_dBm: 6.2,
        optic_tempC: 40,
        cpu1_tempC: 45,
        cpu2_tempC: 46,
    },
};

vm.runInContext(
    "alertConfig = alertConfigFixture; " +
        "latestCore = coreFixture; latestAdvanced = null;",
    context
);

assert.deepEqual(
    Array.from(context.overallHealthState()),
    ["HEALTHY", "good"]
);

vm.runInContext(
    "alertConfig = null; latestCore.metrics.ploam_state = 51;",
    context
);

assert.deepEqual(
    Array.from(context.overallHealthState()),
    ["HEALTHY", "good"]
);

vm.runInContext(
    "alertConfig = alertConfigFixture;",
    context
);

vm.runInContext(
    "alertConfig.ploam.operational_state = 40; " +
        "latestCore.metrics.ploam_state = 40;",
    context
);

assert.deepEqual(
    Array.from(context.overallHealthState()),
    ["HEALTHY", "good"]
);

vm.runInContext(
    "latestCore.metrics.ploam_state = 51;",
    context
);

assert.deepEqual(
    Array.from(context.overallHealthState()),
    ["NOT OPERATIONAL", "bad"]
);

for (const value of [null, "", "not-a-state", Infinity]) {
    context.invalidPloamFixture = value;
    vm.runInContext(
        "latestCore.metrics.ploam_state = invalidPloamFixture;",
        context
    );

    assert.deepEqual(
        Array.from(context.overallHealthState()),
        ["NOT OPERATIONAL", "bad"]
    );
}


console.log(
    "Dashboard PLOAM health follows configured policy"
);

const advancedFields = {
    advancedStatus: {},
    activeAlarms: {},
};
context.document.getElementById = (id) => advancedFields[id] || null;

context.updateAdvancedDisplay({
    enabled: true,
    online: false,
    last_error: "AuthenticationException: Authentication failed",
});
assert.equal(
    advancedFields.advancedStatus.textContent,
    "Advanced telemetry unavailable · AuthenticationException: Authentication failed"
);

for (const [activeAlarmCount, label] of [[null, "Unknown"], [0, "None"], [1, "1"]]) {
    context.updateAdvancedDisplay({
        enabled: true,
        online: true,
        poll_seconds: 30,
        metrics: { active_alarm_count: activeAlarmCount },
    });
    assert.equal(advancedFields.advancedStatus.textContent, "SSH telemetry online · 30s poll");
    assert.equal(advancedFields.activeAlarms.textContent, label);
}

let currentPath;
const paths = [];
const chartContext = {
    setTransform() {},
    clearRect() {},
    fillText() {},
    beginPath() { currentPath = []; },
    moveTo(x) { currentPath.push(["move", x]); },
    lineTo(x) { currentPath.push(["line", x]); },
    stroke() { paths.push(currentPath); },
};
context.getComputedStyle = () => ({ getPropertyValue: () => "#000" });
context.document.getElementById = () => ({
    getBoundingClientRect: () => ({ width: 400 }),
    getContext: () => chartContext,
});

context.drawChart(
    "rxPowerChart",
    [
        { ts: "2026-12-03T00:00:00Z", rx_power_dBm: -20 },
        { ts: "2026-12-03T00:00:01Z", rx_power_dBm: -35 },
        { ts: "2026-12-03T00:00:04Z", rx_power_dBm: null },
        { ts: "2026-12-03T00:00:10Z", rx_power_dBm: -19 },
    ],
    [{ key: "rx_power_dBm", color: "--rx" }],
    value => value.toFixed(1)
);
assert.deepEqual(paths.at(-1), [["move", 60], ["line", 92.4], ["move", 384]]);
