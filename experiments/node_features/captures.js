"use strict";

const captureViewer = (() => {
  const element = (id) => document.getElementById(id);
  const dialog = element("capture-dialog");
  const picker = element("capture-run");
  const filter = element("capture-filter");
  const download = element("capture-download");
  const table = element("packet-rows");
  const wireNames = { trunk: "SW1 ↔ FW1", wan: "FW1 ↔ R2" };
  let history = [],
    testId = "",
    wire = "trunk",
    measurement,
    selected,
    requestNumber = 0,
    connected = false;
  const make = (tag, value, style) => {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (style) el.className = style;
    return el;
  };
  const path = (ext) => "/captures/" + testId + "/" + wire + "." + ext;
  const time = (entry) => entry.time.split(" ").slice(1).join(" ");
  const tunnel = (entry) =>
    entry.policy.vpn === "up" ? "tunnel actif" : "tunnel désactivé";
  const acl = (entry) =>
    entry.policy.acl === "allow" ? "VLAN 20 autorisé" : "VLAN 20 bloqué";

  function renderDetails(frame) {
    const panel = element("packet-details");
    panel.replaceChildren();
    if (!frame) return;
    const data = [
      ["Source MAC", frame.source_mac],
      ["Destination MAC", frame.destination_mac],
    ];
    if (frame.vlan !== null) data.push(["Tag 802.1Q", String(frame.vlan)]);
    if (frame.sport !== undefined)
      data.push(["Ports", frame.sport + " → " + frame.dport]);
    if (frame.flags?.length)
      data.push(["Indicateurs TCP", frame.flags.join(" · ")]);
    if (frame.spi) data.push(["SPI ESP", frame.spi]);
    if (frame.icmp_type !== undefined)
      data.push([
        "Type ICMP",
        { 0: "0 · Réponse", 8: "8 · Requête" }[frame.icmp_type] ||
          String(frame.icmp_type),
      ]);
    if (frame.sequence !== undefined)
      data.push(["Séquence", String(frame.sequence)]);
    const fields = make("dl");
    for (const [key, value] of data)
      if (value !== undefined) {
        const group = make("div");
        group.append(make("dt", key), make("dd", value));
        fields.append(group);
      }
    panel.append(
      make("h4", "Trame " + frame.number + " · " + frame.protocol),
      fields,
    );
  }
  function visible(frame) {
    const value = filter.value;
    if (!value) return true;
    if (value.startsWith("vlan-")) return frame.vlan === Number(value.slice(5));
    return frame.protocol === value;
  }
  function selectFrame(frame) {
    selected = frame.number;
    for (const row of table.rows) {
      const active = Number(row.dataset.number) === selected;
      row.classList.toggle("active", active);
      row.querySelector("button").setAttribute("aria-pressed", String(active));
    }
    renderDetails(frame);
  }
  function renderRows() {
    table.replaceChildren();
    renderDetails(null);
    const all = measurement?.frames || [],
      shown = all.filter(visible);
    element("capture-count").textContent = measurement
      ? shown.length + " / " + all.length + " trames"
      : "";
    for (const frame of shown) {
      const row = make("tr");
      row.dataset.number = frame.number;
      const cell = make("td"),
        button = make("button", frame.number, "frame-number");
      button.setAttribute("aria-label", "Inspecter la trame " + frame.number);
      row.onclick = () => selectFrame(frame);
      cell.append(button);
      row.append(cell);
      for (const value of [
        ((frame.time_us - all[0].time_us) / 1000000).toFixed(6),
        frame.source,
        frame.destination,
        frame.vlan ?? "—",
      ]) {
        row.append(make("td", value));
      }
      const protocol = make("td");
      protocol.append(
        make(
          "span",
          frame.protocol,
          "packet-protocol " + frame.protocol.toLowerCase(),
        ),
      );
      row.append(protocol, make("td", frame.length + " o"));
      table.append(row);
    }
    if (shown.length)
      selectFrame(shown.find((f) => f.number === selected) || shown[0]);
    else if (measurement)
      element("capture-notice").textContent = "Aucune trame pour ce filtre.";
  }
  function renderHeader() {
    element("capture-trunk").setAttribute(
      "aria-pressed",
      String(wire === "trunk"),
    );
    element("capture-wan").setAttribute("aria-pressed", String(wire === "wan"));
    element("capture-link").textContent = wireNames[wire];
    const current = history.find((item) => item.id === testId);
    const earlier = current && history[history.indexOf(current) + 1];
    element("capture-policy").textContent = current
      ? wire === "trunk"
        ? "Sondes HTTPS vers 172.16.0.10:443 · " + acl(current)
        : "Deux pings inter-sites · " +
          tunnel(current) +
          " · " +
          current.esp +
          " ESP / " +
          current.icmp +
          " ICMP en clair"
      : "";
    const comparison = element("capture-compare");
    comparison.hidden = !earlier || wire !== "wan";
    comparison.textContent = comparison.hidden
      ? ""
      : "Test précédent à " +
        time(earlier) +
        " · " +
        tunnel(earlier) +
        " · " +
        earlier.esp +
        " ESP / " +
        earlier.icmp +
        " ICMP en clair";
  }
  async function load(notice = "") {
    const version = ++requestNumber;
    const oldFilter = filter.value;
    measurement = null;
    selected = null;
    download.disabled = true;
    filter.replaceChildren(new Option("Toutes les trames", ""));
    filter.disabled = true;
    renderRows();
    renderHeader();
    if (!testId) return;
    element("capture-notice").textContent = "Lecture de la capture…";
    try {
      const response = await fetch(path("json"), { cache: "no-store" });
      if (!response.ok)
        throw Error(
          response.status === 410
            ? "Ce test a expiré. Choisir un test disponible."
            : "La capture est indisponible.",
        );
      const data = await response.json();
      if (version !== requestNumber) return;
      measurement = data;
      const vlans = [
        ...new Set(data.frames.map((f) => f.vlan).filter((v) => v !== null)),
      ].sort((a, b) => a - b);
      for (const vid of vlans)
        filter.add(new Option("VLAN " + vid, "vlan-" + vid));
      for (const proto of new Set(data.frames.map((f) => f.protocol)))
        filter.add(new Option(proto, proto));
      if ([...filter.options].some((o) => o.value === oldFilter))
        filter.value = oldFilter;
      filter.disabled = false;
      download.disabled = !connected;
      element("capture-notice").textContent = notice;
      renderRows();
      document.querySelector(".packet-scroll").scrollTop = 0;
    } catch (error) {
      if (version === requestNumber)
        element("capture-notice").textContent = error.message;
    }
  }
  function wireSelect(next) {
    if (wire !== next) {
      wire = next;
      filter.value = "";
      load();
    }
  }
  element("capture-trunk").onclick = () => wireSelect("trunk");
  element("capture-wan").onclick = () => wireSelect("wan");
  picker.onchange = () => {
    testId = picker.value;
    load();
  };
  filter.onchange = () => {
    element("capture-notice").textContent = "";
    renderRows();
  };
  element("capture-open").onclick = () => {
    testId = history[0]?.id || "";
    picker.value = testId;
    dialog.showModal();
    load();
  };
  element("capture-close").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    requestNumber++;
    measurement = null;
  });
  download.onclick = async () => {
    const version = requestNumber,
      url = path("pcap"),
      name = "campus-" + wire + "-" + testId + ".pcap";
    try {
      const response = await fetch(url, { cache: "no-store" });
      if (!response.ok)
        throw Error("Téléchargement indisponible pour ce test.");
      const blob = await response.blob();
      if (version !== requestNumber) return;
      const link = make("a");
      link.download = name;
      link.href = URL.createObjectURL(blob);
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (error) {
      if (version === requestNumber)
        element("capture-notice").textContent = error.message;
    }
  };
  return {
    update(next, online) {
      const changed =
        next.map((c) => c.id).join() !== history.map((c) => c.id).join();
      const recovered = online && !connected;
      connected = online;
      history = next;
      element("capture-open").disabled = !connected || !history.length;
      download.disabled = !connected || !measurement;
      if (changed) {
        picker.replaceChildren(
          ...history.map(
            (entry, i) =>
              new Option(
                (i === 0 ? "Dernier test" : "Test précédent") +
                  " · " +
                  time(entry),
                entry.id,
              ),
          ),
        );
        if (!history.some((entry) => entry.id === testId)) {
          testId = history[0]?.id || "";
          picker.value = testId;
          if (dialog.open)
            load("Le test sélectionné a expiré. Le dernier test est affiché.");
        } else {
          picker.value = testId;
          if (dialog.open) renderHeader();
        }
      }
      if (dialog.open && recovered && !changed && !measurement) load();
    },
  };
})();
