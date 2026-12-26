// Lets the tests of the page run in other languages as well. They name buttons and texts in English; here every such
// name is looked up in the page's own list of texts and asked for in the other language. `L_AI_LANGUAGE=ar node --test …`
import * as phone from "../../web/phone/words.ts";
import { en as enDesk } from "../../web/src/words/en.ts";

const code = process.env.L_AI_LANGUAGE;
const desk = await import(`../../web/src/words/${code}.ts`);

/** The few texts of the phone's page stand beside those of L-Ai itself. */
const beside = (words) =>
  Object.fromEntries(Object.entries(words).map(([name, text]) => [`phone:${name}`, text]));
const en = { ...enDesk, ...beside(phone.en) };
const phones = { ...phone };
const theirs = { ...desk[code], ...beside(phones[code]) };

const HOLE = /\{\w+\}/g;
const literal = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** The text as a pattern, where every {value} takes in what stands there. */
const pattern = (text, inside) => text.split(HOLE).map(literal).join(inside);
const forms = (found) => (typeof found === "string" ? [found] : Object.values(found));
const known = Object.entries(en)
  .flatMap(([name, found]) => forms(found).map((text) => [name, text]))
  .filter(([, text]) => text.replace(HOLE, "").trim().length > (text.includes("{") ? 4 : 1))
  .map(([name, text]) => ({
    name,
    holes: text.match(HOLE) ?? [],
    whole: new RegExp(`^${pattern(text, "(.+?)")}$`),
    example: text.replace(HOLE, "X"),
  }))
  .sort((one, other) => one.holes.length - other.holes.length);
const APART = "[\\u2068\\u2069]?";

/** The same in the other language, as a string or as a pattern. What isn't a text of the page stays as it is. */
export function translated(wanted, exact) {
  if (wanted instanceof RegExp) {
    // /^Words$/ and /Words/ are as good as strings; anything more is tried on every text.
    const [, start, words, end] = /^(\^?)([^\\^$.*+?()[\]{}|]+)(\$?)$/.exec(wanted.source) ?? [];
    if (words) return translated(words, Boolean(start && end));
    const same = known.filter(({ example }) => wanted.test(example));
    if (!same.length) return wanted;
    const all = same.flatMap(({ name }) => forms(theirs[name]).map((text) => pattern(text, ".*")));
    return new RegExp([wanted.source, ...all].join("|"));
  }
  const plain = known.filter(({ holes, whole }) => !holes.length && whole.test(wanted));
  const same = plain.length ? plain : known.filter(({ whole }) => whole.test(wanted)).slice(0, 1);
  if (!same.length && !exact) {
    // Only a part of a text was named: look for the whole of it.
    if (!wanted.includes(":") && known.some(({ whole }) => whole.test(`${wanted}:`)))
      return translated(`${wanted}:`);
    const longer = known.filter(({ example }) => example.includes(wanted));
    if (longer.length)
      return new RegExp(
        longer.flatMap(({ name }) => forms(theirs[name]).map((text) => pattern(text, ".*"))).join("|"),
      );
  }
  if (!same.length) return wanted;
  const all = same.flatMap(({ name, holes, whole }) => {
    const values = whole.exec(wanted).slice(1);
    return forms(theirs[name]).map((text) =>
      text
        .split(/(\{\w+\})/)
        .map((part) =>
          holes.includes(part) ? `${APART}${literal(values[holes.indexOf(part)])}${APART}` : literal(part),
        )
        .join(""),
    );
  });
  const either = `(?:${[...new Set(all)].join("|")})`;
  return new RegExp(exact ? `^\\s*${either}\\s*$` : either);
}

let done = false;
/** Changes how Playwright looks for names and texts, in this process. */
export function speakTheirs(page) {
  if (done) return;
  done = true;
  for (const one of [page, page.locator("html")]) {
    const kind = Object.getPrototypeOf(one);
    for (const way of ["getByText", "getByLabel", "getByPlaceholder"]) {
      const usual = kind[way];
      kind[way] = function (text, options) {
        return usual.call(this, translated(text, options?.exact), options);
      };
    }
    const byRole = kind.getByRole;
    kind.getByRole = function (role, options = {}) {
      const { name, ...more } = options;
      return byRole.call(
        this,
        role,
        name === undefined ? options : { ...more, name: translated(name, options.exact) },
      );
    };
    for (const way of ["filter", "locator"]) {
      const usual = kind[way];
      if (usual)
        kind[way] = function (...given) {
          const last = given.at(-1);
          if (last && typeof last === "object" && typeof last.hasText === "string")
            given[given.length - 1] = { ...last, hasText: translated(last.hasText) };
          return usual.apply(this, given);
        };
    }
  }
}
