"use strict";
const byId = id => document.getElementById(id);
const deck = byId("listen");
const play = byId("play");
const seek = byId("seek");
const buttons = deck.querySelectorAll("[data-side]");
const hint = deck.querySelector(".hint");
const defaultHint = hint.textContent;
const bars = deck.querySelector(".bars");
let active = byId("a");
let attempt = 0;

function draw() {
  const time = active.currentTime;
  seek.value = time;
  byId("elapsed").textContent = "0:" + String(Math.floor(time)).padStart(2, "0");
  Array.from(bars.children).forEach((bar, i) => {
    bar.classList.toggle("played", i < time * bars.childElementCount / 30);
  });
}
function status() {
  const playing = !active.paused;
  deck.classList.toggle("playing", playing);
  play.setAttribute("aria-label", playing ? "暂停副歌" : "播放副歌");
}
async function start() {
  const request = ++attempt;
  hint.textContent = defaultHint;
  if (active.error) active.load();
  try {
    await active.play();
  } catch (error) {
    if (request === attempt && error.name !== "AbortError") {
      hint.textContent = "音频加载失败。请检查网络或换用支持 AAC 的浏览器后重试。";
      status();
    }
  }
}
function select(side) {
  const resume = !active.paused;
  const time = active.ended ? 0 : active.currentTime;
  active.pause();
  attempt++;
  active = byId(side);
  active.currentTime = time;
  buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.side === side)));
  deck.querySelector(".vinyl i").dataset.letter = side.toUpperCase();
  bars.replaceChildren(...peaks[side].map(height => {
    const bar = document.createElement("b");
    bar.style.height = Math.max(height, 5) + "%";
    return bar;
  }));
  draw();
  status();
  if (resume) start();
}
deck.querySelectorAll("audio").forEach(audio => {
  for (const event of ["play", "pause", "ended"]) audio.addEventListener(event, status);
  audio.addEventListener("timeupdate", () => { if (audio === active) draw(); });
});
buttons.forEach(button => button.addEventListener("click", () => {
  if (active.id !== button.dataset.side) select(button.dataset.side);
}));
play.addEventListener("click", () => {
  if (active.paused) start();
  else { attempt++; active.pause(); }
});
seek.addEventListener("input", () => {
  active.currentTime = Number(seek.value);
  draw();
});
select("a");

const images = { studio: "本地工作台的灵感采集首页", arrange: "A、B 两版副歌的配器设置", mix: "全曲双轨试听、歌词和封面编辑" };
const steps = document.querySelectorAll(".steps details");
steps.forEach(item => item.addEventListener("toggle", () => {
  if (!item.open) return;
  steps.forEach(other => { if (other !== item) other.open = false; });
  const name = item.dataset.preview;
  byId("preview").alt = images[name];
  byId("full").href = byId("preview").src = "assets/" + name + ".png";
}));

byId("copy").addEventListener("click", async event => {
  const button = event.currentTarget;
  const code = byId("commands");
  try {
    await navigator.clipboard.writeText(code.textContent);
    button.textContent = "已复制";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(code);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    button.textContent = "已选中，请手动复制";
  }
  setTimeout(() => { button.textContent = "复制命令"; }, 2500);
});
