/**
 * Runs inside the page. Records the time between frames, and whether anything that was already there moved within
 * the conversation (scrolling doesn't count).
 */
export function install() {
  window.meter = {
    start(blocks = false) {
      const frames = [];
      const moved = [];
      const places = new Map();
      let last = performance.now();
      let going = true;
      const look = () => {
        const column = document.querySelector(".column");
        if (!column) return;
        const top = column.getBoundingClientRect().top;
        const start = column.getBoundingClientRect().left;
        const all = column.querySelectorAll(
          ".said, .reply, .reply .markdown > *, .reply li, .reply tr, .reply td, .word",
        );
        for (const one of all) {
          const box = one.getBoundingClientRect();
          if (!box.height) continue;
          const place = [box.left - start, box.top - top];
          const before = places.get(one);
          if (!before) places.set(one, place);
          else if (Math.hypot(place[0] - before[0], place[1] - before[1]) > 1) {
            const told = [before, place].map((at) => at.map((number) => number.toFixed(2)));
            moved.push(`${one.className || one.nodeName}: ${told.join(" → ")}`);
            places.set(one, place);
          }
        }
      };
      const step = (now) => {
        frames.push(now - last);
        last = now;
        if (blocks) look();
        if (going) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
      window.meter.end = () => {
        going = false;
        return { frames: frames.slice(2), moved: moved.slice(0, 10), watched: places.size };
      };
    },
    /** A hiccup and a jump on purpose, to see that the meter notices them. */
    spoil() {
      setTimeout(() => {
        const end = performance.now() + 120;
        while (performance.now() < end);
        const first = document.querySelector(".column > *");
        first.style.marginBlockStart = "9px";
        setTimeout(() => first.style.removeProperty("margin-block-start"), 60);
      }, 100);
    },
    /** Opens a chat from the list. Answers with the milliseconds until it was drawn. */
    open: (row) =>
      new Promise((done) => {
        const first = () => document.querySelector(".column [data-message]")?.dataset.message;
        const before = first();
        const start = performance.now();
        document.querySelectorAll(".side .chat .open")[row].click();
        const look = () => {
          const now = first();
          // It is drawn one frame later.
          if (now && now !== before) requestAnimationFrame(() => done(performance.now() - start));
          else requestAnimationFrame(look);
        };
        look();
      }),
  };
}

export class Report {
  failed = false;
  check(name, value, most) {
    if (value > most) this.failed = true;
    console.log(
      `${value > most ? "TOO MUCH" : "ok      "} ${name}: ${Math.round(value * 10) / 10} (at most ${most})`,
    );
  }
  frames(name, { frames }) {
    const times = [...frames].sort((a, b) => a - b);
    const at = (part) => times[Math.floor((times.length - 1) * part)];
    const average = times.reduce((sum, one) => sum + one, 0) / times.length;
    console.log(
      `         ${name}: ${times.length} frames, ${(1000 / average).toFixed(1)} a second, ` +
        `half within ${at(0.5).toFixed(1)} ms, 99% within ${at(0.99).toFixed(1)} ms`,
    );
    this.check(`${name}, frames a second missing from 60`, Math.max(0, 60 - 1000 / average), 1.5);
    this.check(`${name}, longest frame in ms`, times.at(-1), 50);
  }
  moved(name, { moved, watched }) {
    this.check(`${name}, things that moved (of ${watched})`, moved.length, 0);
    if (moved.length) console.log(moved);
  }
  /** The meter has to notice what `spoil` did. */
  proof({ frames, moved }) {
    const works = Math.max(...frames) > 70 && moved.length > 0;
    if (!works) this.failed = true;
    console.log(
      `${works ? "ok      " : "BROKEN  "} the meter notices a hiccup and a jump made on purpose (${Math.round(Math.max(...frames))} ms, ${moved.length})`,
    );
  }
}
