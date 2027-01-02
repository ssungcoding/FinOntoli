"""Stylesheet served at /ui.css for the local FinOntoli web interface."""

STYLE = """
:root {
  color-scheme: light;
  --ink: #142b2e;
  --muted: #546867;
  --teal: #066d61;
  --line: #d5dfdc;
  --canvas: #f5f7f2;
  --paper: #fff;
  --lime: #c8f996;
  --mono: ui-monospace, SFMono-Regular, Menlo, monospace;
}

* { box-sizing: border-box; }
html { scroll-padding-top: 20px; }
body {
  margin: 0;
  background: var(--canvas);
  color: var(--ink);
  font: 16px/1.65 -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans CJK KR", sans-serif;
  word-break: keep-all;
  overflow-wrap: anywhere;
}
a { color: var(--teal); text-decoration: underline; text-underline-offset: 3px; }
a:hover { color: #03493f; }
a:focus-visible, button:focus-visible, input:focus-visible, textarea:focus-visible,
select:focus-visible, summary:focus-visible, [tabindex]:focus-visible {
  outline: 3px solid #367cce;
  outline-offset: 4px;
}

header { background: #fff; border-bottom: 1px solid var(--line); }
.bar, main, footer { max-width: 1210px; margin: auto; }
.bar {
  min-height: 76px;
  display: flex;
  align-items: center;
  gap: clamp(24px, 5vw, 88px);
  padding: 0 36px;
}
.brand {
  font-size: 23px;
  font-weight: 750;
  letter-spacing: -1.3px;
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ink);
  text-decoration: none;
}
.mark {
  width: 35px;
  height: 35px;
  display: grid;
  place-items: center;
  border-radius: 10px 4px 10px 4px;
  background: var(--ink);
  color: var(--lime);
  font: bold 26px/1 Georgia, serif;
  font-style: italic;
}
.bar nav { display: flex; align-self: stretch; gap: 26px; }
.bar nav a {
  display: flex;
  align-items: center;
  text-decoration: none;
  color: #586967;
  font-weight: 600;
  font-size: 14px;
  border-bottom: 2px solid transparent;
  padding-top: 2px;
}
.bar nav a[aria-current=page] { border-color: var(--teal); color: var(--teal); }
.local { margin-left: auto; font-size: 12px; white-space: nowrap; color: var(--muted); }
.local i {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #378260;
  margin-right: 6px;
}

main { padding: 32px 36px 60px; }
.crumb, .cap { font: 600 11px/1.5 var(--mono); letter-spacing: 1.4px; color: var(--muted); }
.crumb span, .cap span { margin: 0 6px; color: #6a8f82; }
.crumb a { text-decoration: none; }
.hero { padding: 39px 0 33px; }
.kicker {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13px;
  font-weight: 680;
  color: var(--teal);
  letter-spacing: .05em;
}
.tick { width: 19px; height: 3px; background: var(--teal); }

h1, h2, h3, p { margin: 0; }
h1 { font-size: clamp(34px, 4.4vw, 59px); letter-spacing: -.065em; line-height: 1.13; margin: 13px 0 14px; font-weight: 730; }
h2 { font-size: clamp(23px, 2.5vw, 33px); line-height: 1.3; letter-spacing: -.055em; margin: 8px 0 20px; }
h3 { font-size: 21px; line-height: 1.4; letter-spacing: -.04em; margin: 8px 0 12px; }
p { margin: 8px 0 12px; line-height: 1.68; }
.hero p { max-width: 760px; color: var(--muted); margin-bottom: 0; }
.compact { padding-top: 30px; }
.small { display: none; }

.columns { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(250px, 1fr); gap: 20px; align-items: start; }
.panel { border: 1px solid var(--line); border-radius: 16px; background: var(--paper); padding: clamp(20px, 2.7vw, 34px); }
.panel + .panel, .report + .report { margin-top: 18px; }
aside { min-width: 0; }
aside > .panel + .panel { margin-top: 16px; }
.form-panel h2 { margin-bottom: 24px; }
.dark { background: #143b36; color: #f4fff8; border-color: #143b36; }
.dark .cap { color: var(--lime); }
.dark h2 { font-size: 32px; margin: 15px 0 20px; }

.steps { counter-reset: step; list-style: none; padding: 0; margin: 0; }
.steps li { position: relative; display: grid; grid-template-columns: 30px 1fr; gap: 0 10px; padding: 9px 0; counter-increment: step; }
.steps li:before { content: counter(step, decimal-leading-zero); font: 12px/23px var(--mono); justify-self: start; color: var(--lime); }
.steps b { line-height: 1.5; }
.steps span { grid-column: 2; font-size: 13px; color: #ccddd4; }

.button + .report { margin-top: 12px; }
.doc-part { border-bottom: 1px solid var(--line); padding: 4px 0 8px; }
.audit-stats { display: flex; flex-wrap: wrap; gap: 9px; margin: 12px 0 16px; }
.audit-stat { border: 1px solid var(--line); border-radius: 9px; background: #f4f7f3; padding: 7px 11px; min-width: 104px; display: flex; flex-direction: column; }
.audit-stat b { font-size: 22px; line-height: 1.3; }
.audit-claim { border: 1px solid var(--line); border-radius: 9px; margin: 8px 0 12px; padding: 12px; }
.audit-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.audit-why { font-size: 14px; }
.audit-good { color: #175b42; background: #e8f5eb; border-color: #b8d9c6; }
.audit-bad { color: #9c3327; background: #fff0ef; border-color: #ebc0ba; }
.audit-warn { color: #815613; background: #fff6df; border-color: #e6d39c; }
.audit-neutral { color: #455a70; background: #eef2f7; border-color: #cbd7e3; }

.workflow { padding: 0; list-style: none; }
.workflow li { background: #f6f8f4; border: 1px solid var(--line); border-radius: 8px; padding: 9px 12px; margin: 5px 0; display: flex; align-items: center; flex-wrap: wrap; gap: 9px; }
.workflow small { flex-basis: 100%; }
.routes { list-style: none; padding: 0; }
.routes li { margin: 8px 0; padding: 12px; background: #f5f8f5; border: 1px solid var(--line); border-radius: 8px; }
.nodes { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 5px; }
.nodes b { background: #e5efe9; color: #1e4f40; border-radius: 6px; padding: 3px 8px; font-size: 13px; }
.nodes span { font: 12px/1.5 var(--mono); color: var(--muted); }

.compare { margin-top: 20px; }
.statusline { margin-top: 12px; display: flex; flex-wrap: wrap; gap: 5px; }
.examples h3 { margin: 9px 0 3px; }
.examples > p { font-size: 13px; }
.examples a { display: flex; align-items: center; justify-content: space-between; border-top: 1px solid var(--line); color: var(--ink); text-decoration: none; font-weight: 600; padding: 12px 0; }
.examples a span { color: var(--teal); }
.muted, small { color: var(--muted); }
small { font-size: 12px; }

form fieldset { border: 0; padding: 0; margin: 0 0 14px; }
legend, .field label { font-size: 14px; font-weight: 650; }
legend { padding: 0; margin-bottom: 6px; }
.modes { display: flex; gap: 9px; }
.modes label { border: 1px solid var(--line); border-radius: 7px; flex: 1; padding: 8px 10px; cursor: pointer; font-size: 14px; }
.modes label:has(input:checked) { background: #e8f2ed; border-color: #6c9c89; color: #134c3f; }
.modes input { accent-color: var(--teal); margin: 0 4px 0 0; }
.field { display: flex; flex-direction: column; gap: 5px; margin: 13px 0; }
.field em { font-size: 10px; color: var(--teal); font-style: normal; font-weight: 600; margin-left: 4px; }
input:not([type=radio],[type=hidden]), textarea, select {
  border: 1px solid #abbbb4;
  background: #fff;
  color: var(--ink);
  border-radius: 7px;
  font: inherit;
  font-size: 15px;
  line-height: 1.5;
  padding: 9px 11px;
  width: 100%;
  min-width: 0;
}
textarea { resize: vertical; min-height: 78px; }
.two, .guide { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.guide { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.guide .panel + .panel { margin-top: 0; }
form:has(#mode-new:checked) .redesign { display: none; }
.redesign { background: #f5f8f5; border-left: 3px solid var(--teal); padding: 1px 14px; }
.action { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 20px; }

button, .button {
  padding: 11px 18px;
  border: 0;
  border-radius: 7px;
  background: var(--teal);
  color: white;
  text-decoration: none;
  font: inherit;
  font-weight: 650;
  cursor: pointer;
  display: inline-block;
}
button:hover, .button:hover { color: white; background: #045349; }
button span { margin-left: 14px; }

details { border-top: 1px solid var(--line); padding: 9px 0; }
summary { cursor: pointer; font-size: 14px; font-weight: 610; padding: 3px 0; }
summary small { font-weight: 400; margin-left: 5px; }
.tags, .jump { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; }
.badge { display: inline-block; border: 1px solid #c8dcd3; background: #edf4ef; color: #245644; border-radius: 99px; font-size: 12px; padding: 2px 8px; }
.jump { margin: 0 0 18px; gap: 8px 20px; }
.jump a { font-weight: 600; font-size: 14px; }
.report > .cap { margin-bottom: 4px; }
.alternative, .claim, .evidence { padding: 16px; border: 1px solid var(--line); border-radius: 10px; min-width: 0; }
.alternative { background: #f7f9f4; }
.alternative.selected-opt { background: #f1f8f4; border-color: var(--teal); box-shadow: 0 0 0 1px rgba(6, 109, 97, .18); }
.alternative h4 { margin: 6px 0 10px; font-size: 18px; line-height: 1.35; }
.report h3 { margin-top: 18px; }
.alternative h3, .evidence h3 { margin-top: 8px; }
.claim + .claim, .evidence + .evidence { margin-top: 10px; }
.claim p, .evidence p { white-space: pre-line; }
.cite, .source { display: inline-block; font-size: 13px; margin-right: 6px; font-weight: 600; }
.evidence:target { outline: 3px solid var(--teal); }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; font-size: 14px; }
dt { font-weight: 600; color: var(--muted); }
dd { margin: 0; }
.alert, .warn { background: #ffefd5; color: #694317; border: 1px solid #dca955; border-radius: 8px; padding: 12px 16px; margin: 0 0 18px; }
.lone { margin: 32px 0; }
.lone h1 { font-size: 34px; }
.report + .button { margin-top: 18px; }
.scroll { overflow: auto; margin: 16px 0; }
table { border-collapse: collapse; width: 100%; font-size: 14px; white-space: nowrap; }
th, td { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: right; }
th:first-child { text-align: left; }
thead { color: #24493f; background: #ebf2eb; }
thead small { font-weight: normal; }
footer { border-top: 1px solid var(--line); display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 20px 36px 32px; font-size: 12px; color: var(--muted); }
footer b { color: var(--ink); margin-right: 11px; }
.skip { position: absolute; top: -90px; left: 10px; background: white; padding: 7px; z-index: 2; }
.skip:focus { top: 10px; }
button:disabled { opacity: .65; cursor: wait; }
.progress-box { margin-top: 18px; padding: 16px; border: 1px solid #b8d9c6; border-radius: 10px; background: #f2f8f4; }
.progress-error { border-color: #dca955; background: #ffefd5; color: #694317; }
.progress-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.progress-head small { margin-left: auto; }
.spinner { width: 15px; height: 15px; border: 2px solid #b8d9c6; border-top-color: var(--teal); border-radius: 50%; animation: spin .9s linear infinite; flex-shrink: 0; }
@keyframes spin { to { transform: rotate(360deg); } }
.progress-steps { list-style: none; padding: 0; margin: 12px 0 0; display: flex; flex-direction: column; gap: 6px; }
.progress-steps li { background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 8px 11px; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 13px; }
.progress-steps li small { flex-basis: 100%; color: var(--muted); }
.stat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0 22px; }
.stat-card { border: 1px solid var(--line); border-radius: 12px; background: var(--paper); padding: 14px 16px; }
.stat-card b { display: block; font-size: 24px; line-height: 1.25; color: var(--teal); margin-top: 4px; }
.stat-card small { display: block; margin-top: 4px; }
.filter-bar { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(180px, 1fr) minmax(140px, .7fr) auto; gap: 10px; align-items: end; }
.filter-bar .field { margin: 0; }
.card-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 10px; }
.button.secondary { background: #edf4ef; color: var(--teal); border: 1px solid #c8dcd3; padding: 6px 12px; font-size: 13px; }
.button.secondary:hover { background: #dcebe2; color: #03493f; }
.method-more { margin-top: 18px; }

@media (max-width: 760px) {
  .stat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .filter-bar { grid-template-columns: minmax(0, 1fr); }
  .bar { min-height: 62px; flex-wrap: wrap; gap: 10px 16px; padding: 9px 16px 0; }
  .brand { font-size: 20px; }
  .mark { width: 30px; height: 30px; font-size: 23px; }
  .bar nav { margin-left: auto; gap: 13px; }
  .bar nav a { min-height: 44px; font-size: 13px; }
  .local { display: none; }
  main { padding: 22px 16px 40px; }
  .hero { padding: 24px 0; }
  .columns, .guide { grid-template-columns: minmax(0, 1fr); }
  .small { display: none; }
  .panel { padding: 19px; }
  .dark h2 br { display: none; }
  .two { gap: 10px; }
  .report .two { grid-template-columns: minmax(0, 1fr); }
  .guide { gap: 12px; }
  .action { align-items: flex-start; flex-direction: column; }
  footer { padding: 16px; flex-direction: column; align-items: flex-start; }
  dl { grid-template-columns: minmax(0, 105px) minmax(0, 1fr); gap: 7px; }
}

@media (max-width: 440px) {
  .small { display: block; }
  .two { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .modes label { font-size: 13px; }
  .bar nav { gap: 10px; }
  .brand { gap: 6px; }
  .hero h1 { font-size: 36px; }
}

@media print {
  header, .jump, footer, .button, .skip { display: none; }
  main { max-width: none; padding: 0; }
  .panel { border-color: #ccc; }
  .claim, .alternative, .evidence { break-inside: avoid; }
  .report + .report { margin-top: 10px; }
}
"""
