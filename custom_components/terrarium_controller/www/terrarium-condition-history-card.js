const APEXCHARTS_URL = "/terrarium_controller_static/apexcharts.min.js";
const CARD_TYPE = "terrarium-condition-history-card";
const CONTROLLER_DOMAIN = "terrarium_controller";

let apexChartsPromise;

function loadApexCharts() {
  if (window.ApexCharts) {
    return Promise.resolve(window.ApexCharts);
  }
  if (!apexChartsPromise) {
    apexChartsPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = APEXCHARTS_URL;
      script.async = true;
      script.onload = () => {
        if (window.ApexCharts) {
          resolve(window.ApexCharts);
        } else {
          reject(new Error("ApexCharts loaded but did not expose window.ApexCharts"));
        }
      };
      script.onerror = () => reject(new Error(`Unable to load ${APEXCHARTS_URL}`));
      document.head.appendChild(script);
    });
  }
  return apexChartsPromise;
}

function historyTimestamp(state) {
  const timestamp =
    state.lc ??
    state.lu ??
    state.last_changed ??
    state.last_updated;
  if (typeof timestamp === "number") {
    return timestamp < 1e12 ? timestamp * 1000 : timestamp;
  }
  return Date.parse(timestamp);
}

function historyValue(state) {
  return state.s ?? state.state;
}

function normalizedStates(states) {
  if (!Array.isArray(states)) {
    return [];
  }
  return states
    .map((state) => ({
      time: historyTimestamp(state),
      state: historyValue(state),
    }))
    .filter((state) => Number.isFinite(state.time))
    .sort((left, right) => left.time - right.time);
}

function addEvents(events, states, key) {
  for (const state of states) {
    let event = events.get(state.time);
    if (!event) {
      event = {};
      events.set(state.time, event);
    }
    event[key] = state.state;
  }
}

function stateKey(states) {
  if (states.some((state) => state === null)) {
    return null;
  }
  return states.map((state) => (state ? "on" : "off")).join("|");
}

function stateCombinations(count) {
  let combinations = [[]];
  for (let index = 0; index < count; index += 1) {
    combinations = combinations.flatMap((combination) => [
      [...combination, true],
      [...combination, false],
    ]);
  }
  return combinations;
}

function buildActualSeries(history, valueEntity, actuators, start, end, colors) {
  if (!actuators.length) {
    return [
      {
        name: "Actual",
        color: colors[0],
        data: buildSensorSeries(
          history,
          valueEntity,
          "Actual",
          start,
          end
        ).data,
      },
    ];
  }
  const events = new Map();
  addEvents(events, normalizedStates(history[valueEntity]), "value");
  actuators.forEach((actuator, index) => {
    addEvents(
      events,
      normalizedStates(history[actuator.entity]),
      `actuator_${index}`
    );
  });

  const series = stateCombinations(actuators.length).map((states, index) => ({
    key: stateKey(states),
    name: `Actual (${actuators
      .map((actuator, stateIndex) =>
        `${actuator.name} ${states[stateIndex] ? "on" : "off"}`
      )
      .join(", ")})`,
    color: colors[index],
    data: [],
  }));
  const seriesByKey = new Map(series.map((item) => [item.key, item]));
  const actuatorStates = actuators.map(() => null);
  let value = null;

  for (const [time, event] of [...events.entries()].sort(
    (left, right) => left[0] - right[0]
  )) {
    const previousValue = value;
    const previousKey = stateKey(actuatorStates);
    if (Object.hasOwn(event, "value")) {
      value = Number(event.value);
      if (!Number.isFinite(value)) {
        value = null;
      }
    }

    actuators.forEach((_actuator, index) => {
      const eventKey = `actuator_${index}`;
      if (Object.hasOwn(event, eventKey)) {
        const state = String(event[eventKey]).toLowerCase();
        actuatorStates[index] =
          state === "on" ? true : state === "off" ? false : null;
      }
    });
    const currentKey = stateKey(actuatorStates);

    if (previousKey && previousKey !== currentKey) {
      const previousSeries = seriesByKey.get(previousKey);
      if (previousValue !== null) {
        previousSeries.data.push([time, previousValue]);
      }
      previousSeries.data.push([time + 1, null]);
      const currentSeries = currentKey ? seriesByKey.get(currentKey) : null;
      for (const item of series) {
        if (item === currentSeries && value !== null) {
          item.data.push([time + 1, value]);
        } else if (item !== previousSeries) {
          item.data.push([time + 1, null]);
        }
      }
      continue;
    }

    if (currentKey && value !== null) {
      const activeSeries = seriesByKey.get(currentKey);
      activeSeries.data.push([time, value]);
      for (const item of series) {
        if (item !== activeSeries) {
          item.data.push([time, null]);
        }
      }
    } else {
      for (const item of series) {
        item.data.push([time, null]);
      }
    }
  }

  const finalKey = stateKey(actuatorStates);
  if (value !== null && finalKey) {
    const finalSeries = seriesByKey.get(finalKey);
    if (finalSeries.data[finalSeries.data.length - 1]?.[0] < end) {
      finalSeries.data.push([end, value]);
    }
  }

  return series;
}

function buildSetpointSeries(history, entity, start, end) {
  const states = normalizedStates(history[entity])
    .map((state) => ({ time: state.time, value: Number(state.state) }))
    .filter((state) => Number.isFinite(state.value));
  const initialState = states.filter((state) => state.time < start).at(-1);
  const points = initialState ? [[start, initialState.value]] : [];
  let value = initialState?.value ?? null;

  for (const state of states) {
    if (state.time < start || state.time > end) {
      continue;
    }
    value = state.value;
    points.push([state.time, value]);
  }
  if (value !== null && points[points.length - 1][0] < end) {
    points.push([end, value]);
  }
  return points;
}

function buildSensorSeries(history, entity, name, start, end) {
  const states = normalizedStates(history[entity]);
  const initialState = states.filter((state) => state.time < start).at(-1);
  const numericValue = (rawValue) => {
    if (rawValue === null || rawValue === undefined || rawValue === "") {
      return null;
    }
    const number = Number(rawValue);
    return Number.isFinite(number) ? number : null;
  };
  let value = initialState ? numericValue(initialState.state) : null;
  const points = value === null ? [] : [[start, value]];

  for (const state of states) {
    if (state.time < start || state.time > end) {
      continue;
    }
    value = numericValue(state.state);
    points.push([state.time, value]);
  }
  if (value !== null && points[points.length - 1][0] < end) {
    points.push([end, value]);
  }
  return { name, data: points };
}

function unitOf(hass, entity, fallback) {
  return hass.states[entity]?.attributes?.unit_of_measurement || fallback;
}

function currentStateText(hass, entity, fallbackUnit, decimals) {
  const current = entity ? hass.states[entity] : undefined;
  if (!current) {
    return "Unavailable";
  }
  if (current.state === "unknown" || current.state === "unavailable") {
    return current.state;
  }
  const value = Number(current.state);
  if (!Number.isFinite(value)) {
    return current.state;
  }
  return `Now ${value.toFixed(decimals)} ${unitOf(hass, entity, fallbackUnit)}`;
}

function rgbColor(value, fallback) {
  if (!Array.isArray(value) || value.length !== 3) {
    return fallback;
  }
  const channels = value.map(Number);
  if (channels.some((channel) => !Number.isFinite(channel))) {
    return fallback;
  }
  return channels.map((channel) => Math.max(0, Math.min(255, Math.round(channel))));
}

function rgbCss(color) {
  return `rgb(${color.join(", ")})`;
}

function rgbHex(color) {
  return `#${color.map((channel) => channel.toString(16).padStart(2, "0")).join("")}`;
}

function minutesOfDay(value, fallback) {
  const match = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(value || "");
  if (!match) {
    return fallback;
  }
  return Math.min(1439, Number(match[1]) * 60 + Number(match[2]));
}

function lightActualText(hass, entityId) {
  if (!entityId) {
    return "Not configured";
  }
  const state = hass.states[entityId];
  if (!state || state.state === "unknown" || state.state === "unavailable") {
    return "Unavailable";
  }
  if (state.state !== "on") {
    return "Off";
  }
  const brightness = state.attributes?.brightness;
  const percentage =
    typeof brightness === "number" ? Math.round((brightness * 100) / 255) : null;
  return percentage === null ? "On" : `On · ${percentage}%`;
}

function scheduledBrightness(
  minutes,
  dayStart,
  dayEnd,
  transition,
  dayBrightness,
  nightBrightness
) {
  if (minutes < dayStart || minutes >= dayEnd) {
    return nightBrightness;
  }
  let progress = 1;
  if (transition > 0 && minutes < dayStart + transition) {
    progress = (minutes - dayStart) / transition;
  } else if (transition > 0 && minutes >= dayEnd - transition) {
    progress = (dayEnd - minutes) / transition;
  }
  return nightBrightness + (dayBrightness - nightBrightness) * progress;
}

function parseRgbColorWaypoints(value) {
  if (typeof value !== "string" || !value.trim()) {
    return [];
  }
  return value.split(",").flatMap((entry) => {
    const match = /^(\d{1,2}):(\d{2})\s*=\s*#?([0-9a-fA-F]{6})$/.exec(
      entry.trim()
    );
    if (!match) {
      return [];
    }
    const minute = Number(match[1]) * 60 + Number(match[2]);
    if (minute > 1439 || Number(match[2]) > 59) {
      return [];
    }
    const hex = match[3];
    return [
      {
        minute,
        color: [
          Number.parseInt(hex.slice(0, 2), 16),
          Number.parseInt(hex.slice(2, 4), 16),
          Number.parseInt(hex.slice(4, 6), 16),
        ],
      },
    ];
  });
}

function interpolateRgb(startColor, endColor, progress) {
  return startColor.map((channel, index) =>
    Math.round(channel + (endColor[index] - channel) * progress)
  );
}

function daytimeRgbAt(
  minutes,
  dayStart,
  dayEnd,
  sunrise,
  daylight,
  sunset,
  waypoints
) {
  const anchors = new Map([
    [dayStart, sunrise],
    [(dayStart + dayEnd) / 2, daylight],
    [dayEnd, sunset],
  ]);
  for (const waypoint of waypoints) {
    if (waypoint.minute > dayStart && waypoint.minute < dayEnd) {
      anchors.set(waypoint.minute, waypoint.color);
    }
  }
  const ordered = [...anchors.entries()].sort(
    (left, right) => left[0] - right[0]
  );
  for (let index = 0; index < ordered.length - 1; index += 1) {
    const [leftMinute, leftColor] = ordered[index];
    const [rightMinute, rightColor] = ordered[index + 1];
    if (minutes <= rightMinute) {
      const progress = (minutes - leftMinute) / (rightMinute - leftMinute);
      return interpolateRgb(leftColor, rightColor, progress);
    }
  }
  return ordered[ordered.length - 1][1];
}

function scheduledRgbAt(
  minutes,
  dayStart,
  dayEnd,
  transition,
  moonlight,
  sunrise,
  daylight,
  sunset,
  waypoints
) {
  if (minutes < dayStart || minutes >= dayEnd) {
    return moonlight;
  }
  const dayColor = daytimeRgbAt(
    minutes,
    dayStart,
    dayEnd,
    sunrise,
    daylight,
    sunset,
    waypoints
  );
  let progress = 1;
  if (transition > 0 && minutes < dayStart + transition) {
    progress = (minutes - dayStart) / transition;
  } else if (transition > 0 && minutes >= dayEnd - transition) {
    progress = (dayEnd - minutes) / transition;
  }
  return interpolateRgb(moonlight, dayColor, progress);
}

function convertTemperature(value, fromUnit, toUnit) {
  if (fromUnit === toUnit) {
    return value;
  }
  if (fromUnit === "°C" && toUnit === "°F") {
    return (value * 9) / 5 + 32;
  }
  if (fromUnit === "°F" && toUnit === "°C") {
    return ((value - 32) * 5) / 9;
  }
  return value;
}

function chartOptions({
  series,
  colors,
  unit,
  start,
  end,
  decimals,
}) {
  return {
    chart: {
      type: "area",
      height: 310,
      animations: { enabled: false },
      toolbar: { show: false },
      zoom: { enabled: false },
      foreColor: "var(--primary-text-color)",
      background: "transparent",
    },
    series,
    colors,
    stroke: {
      curve: series.map((item) =>
        item.name.startsWith("Target ") ? "stepline" : "smooth"
      ),
      width: series.map((item) =>
        item.name.startsWith("Target ") ? 2 : 2.5
      ),
      dashArray: series.map((item) =>
        item.name.startsWith("Target ")
          ? 6
          : item.name === "Room temperature"
            ? 4
            : 0
      ),
      connectNullData: false,
    },
    fill: {
      type: "solid",
      opacity: series.map((item) =>
        item.name.startsWith("Target ") || item.name === "Room temperature"
          ? 0
          : 0.15
      ),
    },
    markers: { size: 0, hover: { size: 4 } },
    legend: {
      position: "bottom",
      fontSize: "10px",
      itemMargin: { horizontal: 8, vertical: 4 },
      markers: { width: 7, height: 7, radius: 7 },
    },
    dataLabels: { enabled: false },
    grid: {
      borderColor: "var(--divider-color)",
      strokeDashArray: 3,
      padding: { left: 8, right: 12 },
    },
    xaxis: {
      type: "datetime",
      min: start,
      max: end,
      labels: {
        datetimeUTC: false,
        datetimeFormatter: { hour: "HH:mm", day: "HH:mm" },
      },
      axisBorder: { show: false },
      axisTicks: { show: false },
    },
    yaxis: {
      title: { text: unit },
      decimalsInFloat: decimals,
    },
    tooltip: {
      shared: true,
      x: { format: "MMM dd, HH:mm" },
      y: { formatter: (value) => (value == null ? "" : `${value.toFixed(decimals)} ${unit}`) },
    },
    noData: { text: "No recorded history for these entities" },
  };
}

function terrariumControllerEntities(hass) {
  if (!hass?.states) {
    return [];
  }
  const requiredAttributes = [
    "temperature_sensor_entity",
    "temperature_target_entity",
    "humidity_sensor_entity",
    "humidity_target_entity",
    "heater_entity",
    "fan_entity",
  ];
  return Object.entries(hass.states)
    .filter(([entityId, state]) => {
      const attributes = state.attributes || {};
      return (
        entityId.startsWith("sensor.") &&
        attributes.controller_domain === CONTROLLER_DOMAIN &&
        requiredAttributes.every(
          (attribute) => typeof attributes[attribute] === "string"
        )
      );
    })
    .map(([entityId, state]) => ({
      entityId,
      name:
        state.attributes.controller_name ||
        state.attributes.friendly_name ||
        entityId,
    }))
    .sort((left, right) => left.name.localeCompare(right.name));
}

class TerrariumConditionHistoryCard extends HTMLElement {
  static getStubConfig(hass) {
    return {
      entity:
        terrariumControllerEntities(hass)[0]?.entityId ||
        "sensor.terrarium_control_status",
      hours_to_show: 24,
    };
  }

  static getConfigElement() {
    return document.createElement("terrarium-condition-history-card-editor");
  }

  setConfig(config) {
    const controllerEntity = config.entity?.trim() || "";
    if (!controllerEntity) {
      const required = [
        "temperature_entity",
        "temperature_target_entity",
        "humidity_entity",
        "humidity_target_entity",
      ];
      for (const key of required) {
        if (typeof config[key] !== "string" || !config[key]) {
          throw new Error(`Missing required card setting: ${key}`);
        }
      }
    }
    if (config.mister_entity !== undefined && typeof config.mister_entity !== "string") {
      throw new Error("mister_entity must be an entity ID when provided");
    }
    const misterEntity = config.mister_entity?.trim() || "";
    if (
      config.room_temperature_entity !== undefined &&
      typeof config.room_temperature_entity !== "string"
    ) {
      throw new Error("room_temperature_entity must be an entity ID when provided");
    }
    const roomTemperatureEntity = config.room_temperature_entity?.trim() || "";

    const hours = Number(config.hours_to_show ?? 24);
    if (!Number.isFinite(hours) || hours < 1 || hours > 168) {
      throw new Error("hours_to_show must be between 1 and 168");
    }
    const refreshInterval = Number(config.refresh_interval ?? 60);
    if (
      !Number.isFinite(refreshInterval) ||
      refreshInterval < 15 ||
      refreshInterval > 3600
    ) {
      throw new Error("refresh_interval must be between 15 and 3600 seconds");
    }

    this.config = {
      title: "",
      hours_to_show: hours,
      refresh_interval: refreshInterval,
      ...config,
    };
    this.config.entity = controllerEntity;
    this.config.hours_to_show = hours;
    this.config.refresh_interval = refreshInterval;
    this.config.mister_entity = misterEntity;
    this.config.room_temperature_entity = roomTemperatureEntity;
    this._renderShell();
  }

  set hass(hass) {
    this._hass = hass;
    this._updateCurrentValues();
    this._start();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._renderShell();
    this._start();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = undefined;
    for (const chart of Object.values(this._charts || {})) {
      chart?.destroy();
    }
    this._charts = {};
  }

  getCardSize() {
    return 10;
  }

  _renderShell() {
    if (!this.config || this.shadowRoot) {
      return;
    }
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          color: var(--primary-text-color);
          font-family: var(--primary-font-family, Roboto, "Noto Sans", sans-serif);
        }
        ha-card { overflow: hidden; border-radius: 18px; }
        .heading { padding: 18px 20px 4px; font-size: 1.2em; font-weight: 500; }
        .charts {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr));
          gap: 16px;
          padding: 12px 16px 16px;
        }
        .chart-panel {
          min-width: 0;
          overflow: hidden;
          border-radius: 18px;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
        }
        .chart-title {
          margin: 0;
          font-size: 0.9em;
          font-weight: 600;
          letter-spacing: 0.045em;
          text-transform: uppercase;
        }
        .chart-heading {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 16px 18px 0;
        }
        .current-value {
          padding: 6px 10px;
          border: 1px solid var(--divider-color);
          border-radius: 999px;
          background: var(--card-background-color);
          font-size: 0.9em;
          font-weight: 600;
          white-space: nowrap;
        }
        .fan-decision {
          margin: 8px 16px 0;
          padding: 14px 18px;
          border-radius: 18px;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
        }
        .fan-decision-heading {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px 12px;
        }
        .fan-decision-title { font-weight: 600; }
        .fan-reason {
          margin-top: 8px;
          color: var(--secondary-text-color);
          line-height: 1.4;
        }
        .fan-reported {
          margin-top: 4px;
          color: var(--secondary-text-color);
          font-size: 0.9em;
        }
        .lighting {
          margin: 8px 16px 0;
          padding: 14px 18px;
          border-radius: 18px;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
        }
        .lighting-heading {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px 12px;
          font-weight: 600;
        }
        .lighting-phase {
          padding: 5px 10px;
          border: 1px solid var(--divider-color);
          border-radius: 999px;
          background: var(--card-background-color);
          white-space: nowrap;
        }
        .light-track {
          display: block;
          width: 100%;
          height: auto;
          margin: 10px 0 0;
          overflow: visible;
        }
        .light-grid {
          stroke: var(--divider-color);
          stroke-width: 1;
        }
        .light-axis-label, .light-time-label {
          fill: var(--secondary-text-color);
          font: 11px var(--primary-font-family, Roboto, "Noto Sans", sans-serif);
        }
        .grow-intensity-line, .rgb-intensity-line {
          fill: none;
          stroke-width: 3;
          stroke-linejoin: round;
          stroke-linecap: round;
        }
        .grow-intensity-line { stroke: #e6a23c; }
        .rgb-intensity-line { stroke: #398be0; }
        .light-current-line {
          stroke: var(--primary-text-color);
          stroke-width: 1.5;
          stroke-dasharray: 4 4;
          opacity: 0.75;
        }
        .light-current-dot {
          stroke: var(--card-background-color);
          stroke-width: 3;
        }
        .light-spectrum {
          position: relative;
          height: 10px;
          margin: 0 2px 4px;
          border-radius: 999px;
        }
        .spectrum-marker {
          position: absolute;
          top: 50%;
          width: 12px;
          height: 12px;
          border: 2px solid var(--card-background-color);
          border-radius: 50%;
          box-shadow: 0 0 0 1px var(--primary-text-color);
          transform: translate(-50%, -50%);
        }
        .light-legend {
          display: flex;
          flex-wrap: wrap;
          gap: 8px 16px;
          color: var(--secondary-text-color);
          font-size: 0.85em;
        }
        .legend-sample {
          display: inline-block;
          width: 17px;
          margin-right: 5px;
          border-top: 3px solid;
          vertical-align: 3px;
        }
        .light-marker {
          position: absolute;
          top: 50%;
          left: 0;
          width: 14px;
          height: 14px;
          border: 2px solid var(--card-background-color);
          border-radius: 50%;
          background: var(--primary-text-color);
          box-shadow: 0 0 0 1px var(--primary-text-color);
          transform: translate(-50%, -50%);
        }
        .light-times, .light-readout {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          gap: 6px 14px;
          color: var(--secondary-text-color);
          font-size: 0.9em;
          line-height: 1.5;
        }
        .light-times {
          position: relative;
          display: block;
          height: 1.5em;
        }
        .light-times span {
          position: absolute;
          white-space: nowrap;
          transform: translateX(-50%);
        }
        .light-times .midnight-start { left: 0; transform: none; }
        .light-times .day-start { left: 25%; }
        .light-times .day-end { left: 75%; }
        .light-times .midnight-end { right: 0; transform: none; }
        .light-readout { margin-top: 8px; }
        .light-color-swatch {
          display: inline-block;
          width: 12px;
          height: 12px;
          margin-right: 5px;
          border: 1px solid var(--divider-color);
          border-radius: 50%;
          vertical-align: -1px;
        }
        .chart { padding: 0 4px 4px; }
        .error { padding: 12px 16px; color: var(--error-color); white-space: pre-wrap; }
        .hidden { display: none; }
      </style>
      <ha-card>
        <div class="heading"></div>
        <div class="error hidden" role="alert"></div>
        <section class="fan-decision" aria-live="polite">
          <div class="fan-decision-heading">
            <span class="fan-decision-title">Ventilation decision</span>
            <span class="current-value fan-state"></span>
          </div>
          <div class="fan-reason"></div>
          <div class="fan-reported"></div>
        </section>
        <section class="lighting" aria-live="polite">
          <div class="lighting-heading">
            <span>Lighting cycle</span>
            <span class="lighting-phase"></span>
          </div>
          <svg class="light-track" viewBox="0 0 600 170" role="img" aria-label="Daily light intensity and color schedule">
            <g class="light-grid">
              <line x1="42" y1="18" x2="580" y2="18"></line>
              <line x1="42" y1="80" x2="580" y2="80"></line>
              <line x1="42" y1="142" x2="580" y2="142"></line>
            </g>
            <g class="light-axis-label">
              <text x="3" y="22">100%</text>
              <text x="10" y="84">50%</text>
              <text x="27" y="146">0%</text>
            </g>
            <path class="grow-intensity-line"></path>
            <path class="rgb-intensity-line"></path>
            <line class="light-current-line" y1="15" y2="152"></line>
            <circle class="light-current-dot" r="6"></circle>
            <g class="light-time-label">
              <text class="midnight-label" y="166" text-anchor="start">00:00</text>
              <text class="day-start-label" y="166" text-anchor="middle"></text>
              <text class="midday-label" y="166" text-anchor="middle">12:00</text>
              <text class="day-end-label" y="166" text-anchor="middle"></text>
              <text class="midnight-end-label" y="166" text-anchor="end">24:00</text>
            </g>
          </svg>
          <div class="light-spectrum" role="img" aria-label="RGB color schedule">
            <span class="spectrum-marker"></span>
          </div>
          <div class="light-legend">
            <span><i class="legend-sample" style="border-color:#e6a23c"></i>Grow intensity</span>
            <span><i class="legend-sample" style="border-color:#398be0"></i>RGB intensity</span>
            <span>Color band · moonlight → sunrise → daylight → sunset</span>
          </div>
          <div class="light-readout">
            <span class="grow-light-readout"></span>
            <span class="rgb-light-readout"></span>
          </div>
          <div class="light-readout light-control-status"></div>
        </section>
        <div class="charts">
          <section class="chart-panel">
            <div class="chart-heading">
              <h2 class="chart-title">Temperature</h2>
              <span class="current-value temperature-current" aria-label="Current temperature"></span>
              <span class="current-value room-temperature-current hidden" aria-label="Current room temperature"></span>
            </div>
            <div class="chart temperature"></div>
          </section>
          <section class="chart-panel">
            <div class="chart-heading">
              <h2 class="chart-title">Humidity</h2>
              <span class="current-value humidity-current" aria-label="Current humidity"></span>
            </div>
            <div class="chart humidity"></div>
          </section>
        </div>
      </ha-card>`;
    this.shadowRoot.querySelector(".heading").textContent =
      this.config.title || "Terrarium climate history";
    this._errorElement = this.shadowRoot.querySelector(".error");
    this._temperatureElement = this.shadowRoot.querySelector(".temperature");
    this._humidityElement = this.shadowRoot.querySelector(".humidity");
    this._temperatureCurrentElement =
      this.shadowRoot.querySelector(".temperature-current");
    this._roomTemperatureCurrentElement = this.shadowRoot.querySelector(
      ".room-temperature-current"
    );
    this._humidityCurrentElement =
      this.shadowRoot.querySelector(".humidity-current");
    this._fanStateElement = this.shadowRoot.querySelector(".fan-state");
    this._fanReasonElement = this.shadowRoot.querySelector(".fan-reason");
    this._fanReportedElement = this.shadowRoot.querySelector(".fan-reported");
    this._lightTrackElement = this.shadowRoot.querySelector(".light-track");
    this._lightSpectrumElement =
      this.shadowRoot.querySelector(".light-spectrum");
    this._spectrumMarkerElement =
      this.shadowRoot.querySelector(".spectrum-marker");
    this._growIntensityElement =
      this.shadowRoot.querySelector(".grow-intensity-line");
    this._rgbIntensityElement =
      this.shadowRoot.querySelector(".rgb-intensity-line");
    this._lightCurrentLineElement =
      this.shadowRoot.querySelector(".light-current-line");
    this._lightCurrentDotElement =
      this.shadowRoot.querySelector(".light-current-dot");
    this._dayStartLabelElement =
      this.shadowRoot.querySelector(".day-start-label");
    this._dayEndLabelElement =
      this.shadowRoot.querySelector(".day-end-label");
    this._middayLabelElement = this.shadowRoot.querySelector(".midday-label");
    this._midnightLabelElement =
      this.shadowRoot.querySelector(".midnight-label");
    this._midnightEndLabelElement =
      this.shadowRoot.querySelector(".midnight-end-label");
    this._lightingPhaseElement = this.shadowRoot.querySelector(".lighting-phase");
    this._growLightReadoutElement =
      this.shadowRoot.querySelector(".grow-light-readout");
    this._rgbLightReadoutElement =
      this.shadowRoot.querySelector(".rgb-light-readout");
    this._lightControlStatusElement =
      this.shadowRoot.querySelector(".light-control-status");
    this._updateCurrentValues();
  }

  _start() {
    if (!this._hass || !this.isConnected || this._timer) {
      return;
    }
    this._refresh();
    this._timer = setInterval(
      () => this._refresh(),
      this.config.refresh_interval * 1000
    );
  }

  async _refresh() {
    if (!this._hass || this._loading || !this.isConnected) {
      return;
    }
    this._loading = true;
    this._showError("");
    try {
      const settings = this._resolvedSettings();
      this._updateCurrentValues(settings);
      this.shadowRoot.querySelector(".heading").textContent =
        this.config.title ||
        `${settings.controller_name || "Terrarium"} climate history`;
      const ApexCharts = await loadApexCharts();
      const end = Date.now();
      const start = end - this.config.hours_to_show * 60 * 60 * 1000;
      const entityIds = [
        settings.temperature_entity,
        settings.temperature_target_entity,
        settings.humidity_entity,
        settings.humidity_target_entity,
        settings.heater_entity,
        settings.fan_entity,
      ].filter(Boolean);
      if (settings.room_temperature_entity) {
        entityIds.push(settings.room_temperature_entity);
      }
      if (settings.mister_entity) {
        entityIds.push(settings.mister_entity);
      }
      const history = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(start).toISOString(),
        end_time: new Date(end).toISOString(),
        entity_ids: entityIds,
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });

      const temperatureUnit = unitOf(this._hass, settings.temperature_entity, "°C");
      const temperatureTargetUnit = unitOf(
        this._hass,
        settings.temperature_target_entity,
        "°C"
      );
      const temperature = buildActualSeries(
        history,
        settings.temperature_entity,
        [
          ...(settings.heater_entity
            ? [{ entity: settings.heater_entity, name: "heater" }]
            : []),
          ...(settings.fan_entity
            ? [{ entity: settings.fan_entity, name: "fan" }]
            : []),
        ],
        start,
        end,
        ["#8e24aa", "#e53935", "#ef6c00", "#1976d2"]
      );
      const temperatureTarget = buildSetpointSeries(
        history,
        settings.temperature_target_entity,
        start,
        end
      ).map(([time, value]) => [
        time,
        convertTemperature(value, temperatureTargetUnit, temperatureUnit),
      ]);
      const roomTemperatureUnit = settings.room_temperature_entity
        ? unitOf(this._hass, settings.room_temperature_entity, "°C")
        : temperatureUnit;
      const roomTemperatureSeries = settings.room_temperature_entity
        ? buildSensorSeries(
            history,
            settings.room_temperature_entity,
            "Room temperature",
            start,
            end
          )
        : null;
      if (roomTemperatureSeries) {
        roomTemperatureSeries.data = roomTemperatureSeries.data.map(
          ([time, value]) => [
            time,
            value === null
              ? null
              : convertTemperature(value, roomTemperatureUnit, temperatureUnit),
          ]
        );
      }

      const humidityActuators = settings.fan_entity
        ? [{ entity: settings.fan_entity, name: "fan" }]
        : [];
      let humidityColors = ["#ef6c00", "#00897b"];
      if (settings.mister_entity) {
        humidityActuators.push({
          entity: settings.mister_entity,
          name: "mister",
        });
        humidityColors = ["#8e24aa", "#ef6c00", "#1976d2", "#00897b"];
      }
      const humidity = buildActualSeries(
        history,
        settings.humidity_entity,
        humidityActuators,
        start,
        end,
        humidityColors
      );
      const humidityTarget = buildSetpointSeries(
        history,
        settings.humidity_target_entity,
        start,
        end
      );
      const humidityUnit = unitOf(this._hass, settings.humidity_entity, "%");

      const temperatureSeries = [
        ...temperature,
        ...(roomTemperatureSeries ? [roomTemperatureSeries] : []),
        { name: "Target temperature", data: temperatureTarget },
      ];
      await this._updateChart(
        this._temperatureElement,
        "temperature",
        ApexCharts,
        chartOptions({
          series: temperatureSeries,
          colors: [
            ...temperature.map((item) => item.color),
            ...(roomTemperatureSeries ? ["#00acc1"] : []),
            "#43a047",
          ],
          unit: temperatureUnit,
          start,
          end,
          decimals: 1,
        })
      );
      const humiditySeries = [
        ...humidity,
        { name: "Target humidity", data: humidityTarget },
      ];
      await this._updateChart(
        this._humidityElement,
        "humidity",
        ApexCharts,
        chartOptions({
          series: humiditySeries,
          colors: [
            ...humidity.map((item) => item.color),
            "#43a047",
          ],
          unit: humidityUnit,
          start,
          end,
          decimals: 0,
        })
      );
    } catch (error) {
      console.error("Terrarium history card failed to update", error);
      this._showError(`Unable to load chart history: ${error.message || error}`);
    } finally {
      this._loading = false;
    }
  }

  async _updateChart(element, key, ApexCharts, options) {
    if (!this._charts) {
      this._charts = {};
    }
    if (this._charts[key]) {
      await this._charts[key].updateOptions(options, false, false, false);
      return;
    }
    this._charts[key] = new ApexCharts(element, options);
    await this._charts[key].render();
  }

  _showError(message) {
    if (!this._errorElement) {
      return;
    }
    this._errorElement.textContent = message;
    this._errorElement.classList.toggle("hidden", !message);
  }

  _updateCurrentValues(settings) {
    if (
      !this._hass ||
      !this._temperatureCurrentElement ||
      !this._roomTemperatureCurrentElement ||
      !this._humidityCurrentElement
    ) {
      return;
    }
    let temperatureEntity;
    let roomTemperatureEntity;
    let humidityEntity;
    if (settings) {
      temperatureEntity = settings.temperature_entity;
      roomTemperatureEntity = settings.room_temperature_entity;
      humidityEntity = settings.humidity_entity;
    } else if (this.config.entity) {
      const attributes =
        this._hass.states[this.config.entity]?.attributes || {};
      temperatureEntity = attributes.temperature_sensor_entity;
      roomTemperatureEntity = attributes.room_temperature_sensor_entity;
      humidityEntity = attributes.humidity_sensor_entity;
    } else {
      temperatureEntity = this.config.temperature_entity;
      roomTemperatureEntity = this.config.room_temperature_entity;
      humidityEntity = this.config.humidity_entity;
    }
    this._temperatureCurrentElement.textContent = currentStateText(
      this._hass,
      temperatureEntity,
      "°C",
      1
    );
    this._roomTemperatureCurrentElement.textContent = roomTemperatureEntity
      ? `Room ${currentStateText(this._hass, roomTemperatureEntity, "°C", 1)}`
      : "";
    this._roomTemperatureCurrentElement.classList.toggle(
      "hidden",
      !roomTemperatureEntity
    );
    this._humidityCurrentElement.textContent = currentStateText(
      this._hass,
      humidityEntity,
      "%",
      0
    );
    const controllerState = this.config.entity
      ? this._hass.states[this.config.entity]
      : undefined;
    const attributes = controllerState?.attributes || {};
    const fanRequested = attributes.fan_requested;
    const requestedSpeed = attributes.fan_speed_percentage;
    this._fanStateElement.textContent =
      typeof fanRequested === "boolean"
        ? `Fan ${fanRequested ? "On" : "Off"}${
            fanRequested && typeof requestedSpeed === "number"
              ? ` · ${requestedSpeed}%`
              : ""
          }`
        : "Fan state unavailable";
    this._fanReasonElement.textContent =
      typeof attributes.fan_reason === "string" && attributes.fan_reason
        ? attributes.fan_reason
        : "Fan reason is unavailable; select the controller's Control status sensor.";
    const reportedSpeed = attributes.fan_speed_reported_percentage;
    this._fanReportedElement.textContent =
      typeof attributes.fan_state_reported === "boolean"
        ? `Device reports ${
            attributes.fan_state_reported
              ? `on${typeof reportedSpeed === "number" ? ` at ${reportedSpeed}%` : ""}`
              : "off"
          }`
        : "";
    this._updateLightingDisplay(attributes);
  }

  _updateLightingDisplay(attributes) {
    if (!this._lightTrackElement) {
      return;
    }
    const moonlight = rgbColor(attributes.rgb_moonlight_color, [0, 102, 255]);
    const sunrise = rgbColor(attributes.rgb_sunrise_color, [255, 150, 80]);
    const daylight = rgbColor(attributes.rgb_daylight_color, [255, 235, 210]);
    const sunset = rgbColor(attributes.rgb_sunset_color, [255, 105, 45]);
    const dayStart = minutesOfDay(attributes.light_day_start, 360);
    const dayEnd = minutesOfDay(attributes.light_day_end, 1200);
    const waypoints = parseRgbColorWaypoints(attributes.rgb_color_waypoints);
    const configuredTransition = Math.max(
      0,
      Number(attributes.light_transition_minutes) || 0
    );
    const transition = Math.min(
      configuredTransition,
      Math.max(0, (dayEnd - dayStart) / 2)
    );
    const stop = (minutes) => `${(minutes / 1440) * 100}%`;
    const colorStops = [];
    for (let minutes = 0; minutes <= 1440; minutes += 15) {
      colorStops.push(
        `${rgbCss(
          scheduledRgbAt(
            minutes,
            dayStart,
            dayEnd,
            transition,
            moonlight,
            sunrise,
            daylight,
            sunset,
            waypoints
          )
        )} ${stop(minutes)}`
      );
    }
    this._lightSpectrumElement.style.background = `linear-gradient(90deg, ${colorStops.join(
      ", "
    )})`;
    const chartX = (minutes) => 42 + (minutes / 1440) * 538;
    const chartY = (intensity) => 142 - (intensity / 100) * 124;
    const growBrightness = Math.max(
      0,
      Number(attributes.grow_light_day_brightness) || 0
    );
    const rgbBrightness = Math.max(
      0,
      Number(attributes.rgb_light_day_brightness) || 0
    );
    const moonBrightness = Math.max(
      0,
      Number(attributes.rgb_moonlight_brightness) || 0
    );
    const growPoints = [];
    const rgbPoints = [];
    for (let minutes = 0; minutes <= 1440; minutes += 15) {
      growPoints.push(
        `${chartX(minutes)},${chartY(
          scheduledBrightness(
            minutes,
            dayStart,
            dayEnd,
            transition,
            growBrightness,
            0
          )
        )}`
      );
      rgbPoints.push(
        `${chartX(minutes)},${chartY(
          scheduledBrightness(
            minutes,
            dayStart,
            dayEnd,
            transition,
            rgbBrightness,
            moonBrightness
          )
        )}`
      );
    }
    this._growIntensityElement.setAttribute("d", `M ${growPoints.join(" L ")}`);
    this._rgbIntensityElement.setAttribute("d", `M ${rgbPoints.join(" L ")}`);
    this._growIntensityElement.style.display = attributes.grow_light_entity
      ? ""
      : "none";
    this._rgbIntensityElement.style.display = attributes.rgb_light_entity
      ? ""
      : "none";
    const dayStartText = attributes.light_day_start || "06:00";
    const dayEndText = attributes.light_day_end || "20:00";
    this._dayStartLabelElement.textContent = dayStartText.slice(0, 5);
    this._dayStartLabelElement.setAttribute("x", chartX(dayStart));
    this._dayEndLabelElement.textContent = dayEndText.slice(0, 5);
    this._dayEndLabelElement.setAttribute("x", chartX(dayEnd));
    this._middayLabelElement.setAttribute("x", chartX(720));
    this._midnightLabelElement.setAttribute("x", chartX(0));
    this._midnightEndLabelElement.setAttribute("x", chartX(1440));

    const now = new Date();
    const currentTime =
      attributes.light_cycle_current_time ||
      now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    const currentMinutes = minutesOfDay(
      currentTime,
      now.getHours() * 60 + now.getMinutes()
    );
    const phase = attributes.light_cycle_phase || "unavailable";
    const phaseLabels = {
      dawn: "Sunrise",
      day: "Daylight",
      dusk: "Sunset",
      moonlight: "Moonlight",
      paused: "Paused",
    };
    this._lightingPhaseElement.textContent = `${
      phaseLabels[phase] || phase
    } · ${currentTime.slice(0, 5)}`;

    const growEntity = attributes.grow_light_entity || "";
    const rgbEntity = attributes.rgb_light_entity || "";
    const growRequested = attributes.grow_light_requested_brightness;
    const rgbRequested = attributes.rgb_light_requested_brightness;
    const requestedColor = rgbColor(attributes.rgb_light_requested_color, moonlight);
    const selectedIntensity = rgbEntity
      ? Number(rgbRequested) || 0
      : Number(growRequested) || 0;
    const currentX = chartX(currentMinutes);
    const currentY = chartY(selectedIntensity);
    this._lightCurrentLineElement.setAttribute("x1", currentX);
    this._lightCurrentLineElement.setAttribute("x2", currentX);
    this._lightCurrentDotElement.setAttribute("cx", currentX);
    this._lightCurrentDotElement.setAttribute("cy", currentY);
    this._lightCurrentDotElement.setAttribute("fill", rgbCss(requestedColor));
    this._spectrumMarkerElement.style.left = `${
      (currentMinutes / 1440) * 100
    }%`;
    this._spectrumMarkerElement.style.backgroundColor = rgbCss(requestedColor);
    this._growLightReadoutElement.textContent = growEntity
      ? `Grow light · ${growRequested ?? 0}% requested · ${lightActualText(
          this._hass,
          growEntity
        )}`
      : "Grow light · Not configured";
    this._rgbLightReadoutElement.innerHTML = "";
    if (rgbEntity) {
      const swatch = document.createElement("span");
      swatch.className = "light-color-swatch";
      swatch.style.backgroundColor = rgbCss(requestedColor);
      swatch.setAttribute("aria-label", `Requested RGB color ${rgbHex(requestedColor)}`);
      this._rgbLightReadoutElement.append(
        document.createTextNode(
          `RGB light · ${rgbRequested ?? 0}% requested · ${lightActualText(
            this._hass,
            rgbEntity
          )} · ${rgbHex(requestedColor)} `
        ),
        swatch
      );
    } else {
      this._rgbLightReadoutElement.textContent = "RGB light · Not configured";
    }
    this._lightControlStatusElement.textContent =
      attributes.light_control_success === false
        ? "Light control issue · Check selected entities and Home Assistant logs"
        : attributes.light_control_success === true
          ? "Light control responding"
          : "Light control status unavailable";
  }

  _resolvedSettings() {
    if (!this.config.entity) {
      return this.config;
    }
    const controller = this._hass.states[this.config.entity];
    if (!controller) {
      throw new Error(`Terrarium controller entity ${this.config.entity} was not found`);
    }
    const attributes = controller.attributes || {};
    const settings = {
      controller_name: attributes.controller_name,
      temperature_entity: attributes.temperature_sensor_entity,
      room_temperature_entity: attributes.room_temperature_sensor_entity || "",
      temperature_target_entity: attributes.temperature_target_entity,
      humidity_entity: attributes.humidity_sensor_entity,
      humidity_target_entity: attributes.humidity_target_entity,
      heater_entity: attributes.heater_entity,
      fan_entity: attributes.fan_entity,
      mister_entity: attributes.mister_entity || "",
    };
    const missing = [
      "temperature_entity",
      "temperature_target_entity",
      "humidity_entity",
      "humidity_target_entity",
    ].filter((key) => typeof settings[key] !== "string" || !settings[key]);
    if (missing.length) {
      throw new Error(
        `Controller ${this.config.entity} is missing chart entities: ${missing.join(", ")}`
      );
    }
    return settings;
  }
}

class TerrariumConditionHistoryCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._config) {
      return;
    }
    const controllers = terrariumControllerEntities(this._hass);
    const signature = JSON.stringify([controllers, this._config]);
    if (signature === this._signature) {
      return;
    }
    this._signature = signature;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    this.shadowRoot.innerHTML = `
      <style>
        .form { display: flex; flex-direction: column; gap: 12px; }
        label { display: flex; flex-direction: column; gap: 4px; }
        select, input {
          box-sizing: border-box;
          width: 100%;
          padding: 8px;
          color: var(--primary-text-color);
          background: var(--card-background-color);
          border: 1px solid var(--divider-color);
          border-radius: 6px;
          font: inherit;
        }
        .hint { color: var(--secondary-text-color); font-size: 0.9em; }
      </style>
      <div class="form">
        <label>
          <span>Terrarium controller</span>
          <select class="entity"></select>
        </label>
        <label>
          <span>Hours of history (1-168)</span>
          <input class="hours" type="number" min="1" max="168" step="1">
        </label>
        <label>
          <span>Card title (optional)</span>
          <input class="title" type="text">
        </label>
        <div class="hint"></div>
      </div>`;

    const entitySelect = this.shadowRoot.querySelector(".entity");
    const currentEntity = this._config.entity || "";
    if (!controllers.length) {
      const option = document.createElement("option");
      option.value = currentEntity;
      option.textContent = "No Terrarium Controller entities found";
      entitySelect.appendChild(option);
    } else {
      for (const controller of controllers) {
        const option = document.createElement("option");
        option.value = controller.entityId;
        option.textContent = `${controller.name} (${controller.entityId})`;
        entitySelect.appendChild(option);
      }
    }
    entitySelect.value = currentEntity;
    entitySelect.addEventListener("change", () =>
      this._changed({ entity: entitySelect.value })
    );

    const hoursInput = this.shadowRoot.querySelector(".hours");
    hoursInput.value = this._config.hours_to_show ?? 24;
    hoursInput.addEventListener("change", () => {
      const hours = Number(hoursInput.value);
      if (Number.isFinite(hours) && hours >= 1 && hours <= 168) {
        this._changed({ hours_to_show: hours });
      }
    });

    const titleInput = this.shadowRoot.querySelector(".title");
    titleInput.value = this._config.title || "";
    titleInput.addEventListener("change", () => {
      const title = titleInput.value.trim();
      this._changed({ title });
    });

    this.shadowRoot.querySelector(".hint").textContent = controllers.length
      ? "Actual and target entities are discovered from the selected controller."
      : "Set up Terrarium Controller first, then select its controller entity.";
  }

  _changed(update) {
    this._config = { ...this._config, ...update };
    this._signature = undefined;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: this._config },
        bubbles: true,
        composed: true,
      })
    );
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, TerrariumConditionHistoryCard);
}
if (!customElements.get(`${CARD_TYPE}-editor`)) {
  customElements.define(
    `${CARD_TYPE}-editor`,
    TerrariumConditionHistoryCardEditor
  );
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "Terrarium Condition History",
    description: "Shows terrarium temperature and humidity history, with optional room temperature.",
    preview: true,
  });
}
