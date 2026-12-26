"""Region buttons on the phone remote (karaoke-display/remote.html), run with Node.

ANSWER is what REAPER 7.45 really said to TRANSPORT;REGION for a project with
awkward region names. The page tests run all of the page's scripts with a
stand-in for the browser and for REAPER.
"""
import json
import re
import subprocess

import pytest

from test_remote_page import NODE, PAGE, js

pytestmark = pytest.mark.skipif(NODE is None, reason="Node is needed to run the page's JavaScript")

ANSWER = (
    "TRANSPORT\t0\t0.000000\t0\t1.1.00\t1.1.00\n"
    "REGION_LIST\n"
    "REGION\tIntro\t1\t2.000000000000000\t6.000000000000000\t0\n"
    "REGION\tVerse \"one\" <b>x</b> & 'y'\t2\t6.000000000000000\t12.000000000000000\t0\n"
    "REGION\t\t3\t8.000000000000000\t10.000000000000000\t0\n"
    "REGION\tПрипев 副歌 عربي\t4\t12.000000000000000\t18.000000000000000\t0\n"
    "REGION\tback\\\\slash \\\\t not a tab\t5\t12.000000000000000\t18.000000000000000\t0\n"
    "REGION\tTAB\\there\t7\t20.000000000000000\t24.000000000000000\t0\n"
    "REGION_LIST_END\n")


def regions(text):
    return js(f"regionsInAnswer({json.dumps(text)}) ?? 'no list'")


def test_reads_reapers_answer():
    assert regions(ANSWER) == [
        {"id": "1", "name": "Intro", "start": 2, "end": 6},
        {"id": "2", "name": "Verse \"one\" <b>x</b> & 'y'", "start": 6, "end": 12},
        {"id": "3", "name": "", "start": 8, "end": 10},
        {"id": "4", "name": "Припев 副歌 عربي", "start": 12, "end": 18},
        {"id": "5", "name": "back\\slash \\t not a tab", "start": 12, "end": 18},
        {"id": "7", "name": "TAB\there", "start": 20, "end": 24},
    ]


def test_sorted_by_time_and_broken_lines_left_out():
    text = ("REGION_LIST\r\nREGION\tlate\t1\t9\t12\r\nREGION\tlong\t2\t1\t8\r\nREGION\tshort\t3\t1\t4\r\n"
            "REGION\tempty\t4\t5\t5\r\nREGION\tcut off\t5\r\nREGION_LIST_END\r\n")
    assert [r["name"] for r in regions(text)] == ["short", "long", "late"]


def test_no_regions_is_not_the_same_as_no_list():
    assert regions("REGION_LIST\nREGION_LIST_END\n") == []
    assert regions("TRANSPORT\t1\t3.0\t0\n") == "no list"
    assert regions("REGION_LIST\nREGION\tA\t1\t0\t4\n") == "no list"   # cut off half way


def test_the_loop_is_the_region_and_a_tiny_one_has_none():
    assert js("regionLoop({start: 12.5, end: 18.25})") == {"start": 12.5, "end": 18.25}
    assert js("regionLoop({start: 12.5, end: 12.55})") is None


def buttons(pos, loop="null", text=ANSWER):
    return js(f"regionButtons(regionsInAnswer({json.dumps(text)}), {pos}, {loop})")


def test_button_words():
    b = buttons(0)
    assert [x["label"] for x in b][:3] == ["Intro", "Verse \"one\" <b>x</b> & 'y'", "Region 3"]
    assert (b[2]["when"], b[2]["title"]) == ("0:08", "Loop Region 3, 0:08 to 0:10")


def test_every_overlapping_region_that_is_playing_is_marked():
    def here(pos):
        return [x["region"]["id"] for x in buttons(pos) if x["here"]]
    assert here(1) == []
    assert here(5.99) == ["1"]
    assert here(6) == ["2"]          # the end of one is the start of the next
    assert here(9) == ["2", "3"]
    assert here(10) == ["2"]


def test_only_the_region_being_looped_says_so():
    looped = [x for x in buttons(9, "{start: 8, end: 10}") if x["looped"]]
    assert [(x["region"]["id"], x["when"]) for x in looped] == [("3", "▶ 0:08, looping")]
    assert not any(x["looped"] for x in buttons(9, "{start: 8, end: 11}"))


def test_two_regions_with_one_number_keep_apart():
    text = "REGION_LIST\nREGION\tA\t1\t0\t4\nREGION\tB\t1\t4\t8\nREGION_LIST_END\n"
    assert [x["key"] for x in buttons(0, text=text)] == ["1", "1/2"]


# --- the whole page, with a stand-in for the browser and for REAPER ----------

STAND_IN = r"""
class El {
  constructor() { Object.assign(this, { children: [], dataset: {}, attrs: {}, classes: new Set(), text: "", added: 0 });
    this.classList = { toggle: (c, on) => (on ? this.classes.add(c) : this.classes.delete(c)), remove: (c) => this.classes.delete(c) }; }
  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this.text; }
  set textContent(t) { this.children = []; this.text = String(t); }
  set innerHTML(t) { if (t) throw new Error("innerHTML"); this.children = []; }
  set className(c) { this.classes = new Set(c.split(" ")); }
  get firstChild() { return this.children[0]; }
  get lastChild() { return this.children.at(-1); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  append(...c) { c.forEach((x) => this.insertBefore(x, null)); }
  appendChild(c) { this.insertBefore(c, null); }
  insertBefore(c, next) { c.remove(); this.added++; c.parent = this;
    this.children.splice(next ? this.children.indexOf(next) : this.children.length, 0, c); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((x) => x !== this); this.parent = null; }
  addEventListener() {}
}
const ids = {};
globalThis.window = { addEventListener() {} };
globalThis.document = { getElementById: (id) => (ids[id] ??= new El()), createElement: () => new El(), querySelectorAll: () => [] };
globalThis.location = { search: "" };
const store = () => ({ getItem: () => null, setItem() {} });
Object.defineProperty(globalThis, "localStorage", { value: store() });
Object.defineProperty(globalThis, "sessionStorage", { value: store() });
let tick; globalThis.setInterval = (f) => { tick = f; };

const reaper = { playing: 0, pos: 0, repeat: 0, sel: [0, 0], loop: [0, 0], list: true, sent: [],
  regions: [["Intro", 1, 2, 6], ["Solo", 2, 8, 12]] };
globalThis.fetch = async (url) => {
  let out = "";
  for (const c of url.replace("/_/", "").split(";")) {
    const last = c.split(/[/:]/).at(-1);
    if (!/^(TRANSPORT|GET|TRACK|REGION)/.test(c)) reaper.sent.push(c);
    if (c === "TRANSPORT") out += `TRANSPORT\t${reaper.playing}\t${reaper.pos}\t${reaper.repeat}\n`;
    else if (c === "GET/REPEAT") out += `GET/REPEAT\t${reaper.repeat}\n`;
    else if (c === "REGION") { if (reaper.list) out += ["REGION_LIST", ...reaper.regions.map((r) => ["REGION", ...r, 0].join("\t")), "REGION_LIST_END", ""].join("\n"); }
    else if (c.startsWith("SET/POS/")) reaper.pos = Number(last);
    else if (c.startsWith("SET/REPEAT/")) reaper.repeat = Number(last);
    else if (c.startsWith("OSC/loop/start/time")) reaper.loop[0] = Number(last);
    else if (c.startsWith("OSC/loop/end/time")) reaper.loop[1] = Number(last);
    else if (c === "40625") reaper.sel[0] = reaper.pos;
    else if (c === "40626") reaper.sel[1] = reaper.pos;
    else if (c === "40020") { reaper.sel = [0, 0]; reaper.loop = [0, 0]; }
    else if (c === "1007") reaper.playing = 1;
    else if (c === "1008") reaper.playing = 2;
  }
  return { ok: true, status: 200, text: async () => out };
};
const settle = () => new Promise((r) => setTimeout(r, 5));
const box = () => ids["regions"].children;
const words = () => box().map((b) => b.children.map((c) => c.textContent).join(" | "));
const hidden = () => ids["region-section"].classes.has("hidden");
const click = (id) => ids[id].onclick({ preventDefault() {}, stopPropagation() {} });
const poll2 = async () => { await tick(); await settle(); };
const out = {};
"""


def page(steps: str):
    """Run every script of the page, then the steps; gives back what they put in out."""
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", PAGE.read_text(encoding="utf-8"), re.S)
    code = "\n".join(s.replace('"use strict";', "") for s in scripts)
    program = f"{STAND_IN}\n{code}\n(async () => {{ await settle();\n{steps}\nprocess.stdout.write(JSON.stringify(out)); }})();"
    # Through stdin: Windows allows no command this long.
    result = subprocess.run([NODE, "-"], input=program, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_a_tap_loops_the_region_from_its_start_and_stop_loop_clears_it():
    out = page("""
      reaper.playing = 1; reaper.pos = 3; await poll2();
      reaper.sent = []; box()[1].onclick(); await settle();
      out.sent = [...reaper.sent]; out.reaper = [reaper.playing, reaper.pos, reaper.repeat, reaper.sel, reaper.loop];
      out.words = words(); out.pressed = box().map((b) => b.attrs["aria-pressed"]); out.status = ids["loop-status"].textContent;
      click("stop-loop"); await settle();
      out.after = [reaper.repeat, reaper.loop, words(), ids["loop-status"].textContent];""")
    assert out["sent"][0] == "1008" and out["sent"][-1] == "1007"   # quiet while the loop is set
    assert out["reaper"] == [1, 8, 1, [8, 12], [8, 12]]
    assert out["words"] == ["Intro | 0:02", "Solo | ▶ 0:08, looping"]
    assert out["pressed"] == ["false", "true"]
    assert out["status"] == "Looping 0:08 to 0:12"
    assert out["after"] == [0, [0, 0], ["Intro | 0:02", "Solo | ▶ 0:08"], "No loop"]


def test_a_region_loop_can_speed_up_and_an_ab_loop_replaces_it():
    out = page("""
      box()[0].onclick(); await settle();
      click("ramp-toggle"); await settle(); out.ramp = ids["ramp-status"].textContent;
      reaper.pos = 3; await poll2(); click("mark-a"); reaper.pos = 5; await poll2(); click("mark-b"); await settle();
      out.loop = reaper.loop; out.words = words();""")
    assert out["ramp"] == "Speeding up: 60%, next pass 65%"
    assert out["loop"] == [3, 5]
    assert not any("looping" in w for w in out["words"])


def test_changes_in_reaper_show_without_a_reload_and_keep_the_same_button():
    out = page("""
      const solo = box()[1];
      reaper.regions = [["Guitar solo", 2, 1, 5], ["Intro", 1, 2, 6], ["End", 3, 20, 24]]; await poll2();
      out.words = words(); out.same = box()[0] === solo; out.label = solo.attrs["aria-label"];
      reaper.regions = [["End", 3, 20, 24]]; const end = box()[2]; const added = ids["regions"].added; await poll2();
      out.left = words(); out.untouched = box()[0] === end && ids["regions"].added === added;""")
    assert out["words"] == ["Guitar solo | 0:01", "Intro | 0:02", "End | 0:20"]
    assert out["same"] and out["label"] == "Loop Guitar solo, 0:01 to 0:05"
    assert out["left"] == ["End | 0:20"] and out["untouched"]


def test_an_answer_without_the_list_changes_nothing_and_no_regions_hides_the_section():
    out = page("""
      const before = [...box()], added = ids["regions"].added;
      reaper.list = false; await poll2(); await poll2();
      out.kept = box().length === 2 && box().every((b, i) => b === before[i]) && ids["regions"].added === added && !hidden();
      reaper.list = true; reaper.regions = []; await poll2(); out.none = [box().length, hidden()];""")
    assert out == {"kept": True, "none": [0, True]}


def test_a_name_is_shown_as_text_never_as_html():
    # The stand-in fails if the page sets innerHTML to anything.
    out = page("""
      reaper.regions = [["<img src=x onerror=alert(1)> & \\"q\\" 'r'", 1, 0, 4]]; await poll2(); out.words = words();""")
    assert out["words"] == ["<img src=x onerror=alert(1)> & \"q\" 'r' | ▶ 0:00"]
