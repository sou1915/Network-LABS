// Small isometric network appliances. All artwork is drawn locally.
const paths = {
  switch: "M3 6H21V18H3Z M6 10h3M11 10h3M16 10h2M6 14h2M11 14h2M16 14h2",
  terminal: "M4 5l7 7-7 7M13 19h7",
  vendors: "M3 5h18v14H3zM6 9l3 3-3 3M12 15h5",
  rules: "M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4M14 10v4M6 16v4",
  up: "M6 15l6-6 6 6",
  trash: "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7",
  web: "M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0 M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20",
  dns: "M3 3h18v7H3zM3 14h18v7H3z M6 6.5h1M6 17.5h1 M16 6.5h2M16 17.5h2",
  services: "M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 12l3 3 5-6",
  map: "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
  packet:
    "M3 6.5 12 2l9 4.5v11L12 22l-9-4.5z M3 6.5l9 5 9-5 M12 11.5V22 M7 4.5l9 5",
  route:
    "M5 3a3 3 0 1 0 .01 0 M19 15a3 3 0 1 0 .01 0 M8 6h8a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h8",
  play: "M6 4 20 12 6 20Z",
  pause: "M7 5v14 M17 5v14",
  stop: "M5 5h14v14H5z",
  next: "M5 5l10 7-10 7zM19 5v14",
  prev: "M19 5 9 12l10 7zM5 5v14",
  flip: "M3 7h17l-4-4 M21 17H4l4 4",
  down: "M6 9l6 6 6-6",
  right: "M9 6l6 6-6 6",
  export: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  sun: "M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0 M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
  moon: "M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10Z",
  ok: "M5 12l5 5L20 7",
  close: "M5 5l14 14M5 19 19 5",
  plus: "M5 12h14 M12 5v14",
  minus: "M5 12h14",
  fit: "M8 4H4v4M16 4h4v4M4 16v4h4M16 20h4v-4",
  chip: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
  memory: "M3 6h18v11H3zM7 10v3m5-3v3m5-3v3M6 17v2m4-2v2m4-2v2m4-2v2",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  activity: "M2 12h5l3-8 4 16 3-8h5",
  port: "M3 5h18v14H3zM7 5v5m3-5v5m4-5v5m3-5v5M8 15h8",
  clock: "M12 3a9 9 0 1 0 .01 0 M12 7v5l4 2",
  shield: "M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6",
  reset: "M3 5v6h6M4 10a8 8 0 1 1 1 8",
  folder: "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z",
};
export function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${name === "play" ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
}
export const defs = `<defs>
${Object.entries({
  top: ["#a4c9ff", "#5689ff", "#455ef2"],
  front: ["#527cff", "#293ec4", "#22238e"],
  steel: ["#a6ccff", "#657fab", "#414c80"],
  glass: ["#192947", "#172659", "#10162e"],
  sw: ["#75ece2", "#1caaa9", "#117882"],
  swfront: ["#309fa8", "#106e83", "#11465c"],
  pcBody: ["#b3b7ff", "#8577f4", "#4c46bb"],
  screen: ["#302c78", "#16183f", "#171834"],
})
  .map(
    ([id, stops]) =>
      `<linearGradient id="${id}" x2="0.85" y2="0.7">${stops.map((c, i) => `<stop offset="${i * 50}%" stop-color="${c}"/>`).join("")}</linearGradient>`,
  )
  .join("")}
<linearGradient id="brick" x2=".4" y2="1"><stop stop-color="#ffbf6b"/><stop offset=".54" stop-color="#ff764a"/><stop offset="1" stop-color="#d5364b"/></linearGradient>
<symbol id="firewall" viewBox="0 0 110 90">
 <path d="M6 61 28 51 104 70 82 82Z" fill="#091329" opacity=".32"/>
 <path d="M10 16 29 7 101 23 82 32Z" fill="#ffcf98" stroke="#ffe7be"/>
 <path d="M82 32 101 23V66L82 76Z" fill="#b83e45" stroke="#f4735b"/>
 <g transform="matrix(1 .22 0 1 10 16)">
 <rect width="72" height="44" rx="2" fill="url(#brick)" stroke="#ffcb88"/>
 <path d="M0 11H72M0 22H72M0 33H72M24 0v11M48 0v11M12 11v11M36 11v11M60 11v11M24 22v11M48 22v11M12 33v11M36 33v11M60 33v11" stroke="#952f46" stroke-width="2" opacity=".72"/>
 </g>
 <path d="M83 43 101 34M83 54 101 45M83 65 101 56" stroke="#772f4f" stroke-width="2"/>
 <path d="M49 25 30 30V44Q30 59 49 69Q68 59 68 44V30Z" fill="#1c2946" stroke="#fff2ca" stroke-width="2.6" stroke-linejoin="round"/>
 <path d="M41 43V39A8 8 0 0 1 57 39V43" fill="none" stroke="#fff2ca" stroke-width="3"/>
 <rect x="38" y="42" width="22" height="14" rx="3" fill="#ffe1ac"/>
 <path d="M49 47v4" stroke="#1c2946" stroke-width="3" stroke-linecap="round"/>
</symbol>
<symbol id="router" viewBox="0 0 110 90">
 <ellipse cx="55" cy="71" rx="39" ry="13" fill="#091329" opacity=".4"/>
 <path d="M10 30v24a45 21 0 0 0 90 0V30" fill="url(#front)" stroke="#687dff"/>
 <path d="M11 49a44 21 0 0 0 88 0" fill="none" stroke="#17258b" stroke-width="2"/>
 <ellipse cx="55" cy="30" rx="45" ry="21" fill="url(#top)" stroke="#bedfff" stroke-width="1.5"/>
 <g transform="translate(55 30) scale(1 .47) rotate(45)" fill="white">
 <path id="ar" d="M-6-4h25v-7L34 0 19 11V4H-6Z"/>
 <use href="#ar" transform="rotate(180)"/><use href="#ar" transform="rotate(90)"/><use href="#ar" transform="rotate(-90)"/>
 </g>
 <g fill="#7effda"><circle cx="28" cy="55" r="1.8"/><circle cx="35" cy="58" r="1.8"/><circle cx="42" cy="60" r="1.8"/></g>
 <path d="M72 58l14-4" stroke="#b9e2ff" stroke-width="2" stroke-linecap="round"/>
</symbol>
<symbol id="switch" viewBox="0 0 110 90">
 <path d="M4 49 44 30 106 55 65 79Z" fill="#081631" opacity=".3"/>
 <path d="M4 33 45 16 106 38V56L65 74 4 51Z" fill="url(#swfront)" stroke="#53cfc9" stroke-linejoin="round"/>
 <path d="M65 55 106 38V56L65 74Z" fill="#135467"/>
 <path d="M4 33 45 14 106 38 65 56Z" fill="url(#sw)" stroke="#9effee" stroke-linejoin="round"/>
 <g transform="matrix(.85 .32 -.72 .35 54 35)" fill="white"><path d="M-23-11H9v-7L23-8 9 2v-7h-32Z"/><path transform="rotate(180)" d="M-23-11H9v-7L23-8 9 2v-7h-32Z"/></g>
 <g transform="matrix(1 .37 0 1 9 39)">${Array.from({ length: 8 }, (_, i) => `<rect x="${i * 6.5}" y="0" width="5" height="7" rx=".8" fill="#0d3046"/><rect x="${i * 6.5}" y="8" width="3" height="1.7" fill="${i % 3 ? "#6afada" : "#ffe688"}"/>`).join("")}</g>
 <path d="M73 59 98 48M73 63 98 52" stroke="#0b344e" stroke-width="2"/>
</symbol>
<symbol id="pc" viewBox="0 0 110 90">
 <path d="M15 68 61 48 99 65 51 86Z" opacity=".25" fill="#070e26"/>
 <path d="M29 66 57 54 76 62 47 75Z" fill="url(#pcBody)" stroke="#b8c5ff"/>
 <path d="M45 46v19l8 4 7-4V46Z" fill="#807ee2"/>
 <g transform="matrix(1 .32 0 1 16 2)">
 <rect width="71" height="51" rx="5" fill="url(#pcBody)" stroke="#d2dcff" stroke-width="1.5"/>
 <rect x="4" y="4" width="63" height="40" rx="3" fill="url(#screen)"/>
 <path d="M12 14l6 5-6 5m10 0h10" stroke="#92fff1" fill="none" stroke-width="2.7"/>
 <path d="M11 33h20m3 0h10" stroke="#777dfa" stroke-width="2"/>
 <circle cx="62" cy="47" r="1" fill="#70fff3"/></g>
 <path d="M10 63 21 59 63 74 51 80Z" fill="#a4a8ff" stroke="#c4caff"/>
 <path d="M17 63l36 13m-33-15 36 13" stroke="#5654be" stroke-width="1.4" stroke-dasharray="3 1"/>
</symbol></defs>`;
