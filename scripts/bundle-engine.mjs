// Puts a Python of its own, the engine and the built page into desktop/resources/engine, ready to be packaged.
// Needs `uv`, `cargo` and a built page (`npm run build`).
import { execFileSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const PYTHON = "3.13.18";
const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "desktop", "resources", "engine");
const work = join(root, "desktop", "resources", ".work");
const windows = process.platform === "win32";
const run = (...parts) =>
  execFileSync(parts[0], parts.slice(1), { cwd: root, stdio: ["ignore", "inherit", "inherit"] });

if (!existsSync(join(root, "web", "dist", "index.html"))) throw new Error("Run `npm run build` first.");
rmSync(out, { recursive: true, force: true });
rmSync(work, { recursive: true, force: true });
mkdirSync(work, { recursive: true });

// 1. Python itself, without the parts that L-Ai never uses.
run("uv", "python", "install", PYTHON, "--install-dir", join(work, "python"), "--no-bin", "--no-registry");
const found = readdirSync(join(work, "python")).find((name) => name.startsWith(`cpython-${PYTHON}`));
cpSync(join(work, "python", found), join(out, "python"), { recursive: true, verbatimSymlinks: true });
const library = windows ? join(out, "python", "Lib") : join(out, "python", "lib", "python3.13");
const python = windows ? join(out, "python", "python.exe") : join(out, "python", "bin", "python3.13");
for (const name of [
  "test",
  "idlelib",
  "tkinter",
  "turtledemo",
  "turtle.py",
  "ensurepip",
  "lib2to3",
  "EXTERNALLY-MANAGED",
])
  rmSync(join(library, name), { recursive: true, force: true });
rmSync(join(library, "site-packages"), { recursive: true, force: true });
const spare = windows
  ? ["include", "libs", "tcl", "Scripts", "DLLs/_tkinter.pyd", "DLLs/tcl86t.dll", "DLLs/tk86t.dll"]
  : ["include", "share"];
for (const name of spare) rmSync(join(out, "python", name), { recursive: true, force: true });
if (!windows) {
  // The interpreter has the library built in; the separate one is for programs that embed Python.
  for (const name of readdirSync(join(out, "python", "lib")))
    if (/^(tcl|tk|itcl|thread|libtcl|libtk|libpython|pkgconfig)/.test(name))
      rmSync(join(out, "python", "lib", name), { recursive: true, force: true });
  for (const name of readdirSync(join(out, "python", "bin")))
    if (name !== "python3.13") rmSync(join(out, "python", "bin", name), { force: true });
  for (const name of readdirSync(join(library, "lib-dynload")))
    if (name.startsWith("_tkinter")) rmSync(join(library, "lib-dynload", name));
}

// 2. The engine and exactly the packages in its lock file.
const list = join(work, "requirements.txt");
run("uv", "export", "--project", "engine", "--frozen", "--no-dev", "--no-emit-project", "-q", "-o", list);
run("uv", "build", "--project", "engine", "--wheel", "-q", "-o", join(work, "wheel"), "engine");
const wheel = readdirSync(join(work, "wheel")).find((name) => name.endsWith(".whl"));
const target = join(library, "site-packages");
run("uv", "pip", "install", "-q", "--python", python, "--target", target, "--require-hashes", "-r", list);
run(
  "uv",
  "pip",
  "install",
  "-q",
  "--python",
  python,
  "--target",
  target,
  "--no-deps",
  join(work, "wheel", wheel),
);
rmSync(join(target, "bin"), { recursive: true, force: true });

// 3. The page.
cpSync(join(root, "web", "dist"), join(target, "l_ai", "page"), { recursive: true });

// 4. The program for L-Ai's own way between devices.
const link = windows ? "l-ai-link.exe" : "l-ai-link";
const built = process.env.CARGO_TARGET_DIR ?? join(root, "link", "target");
run(
  "cargo",
  "build",
  "--release",
  "--locked",
  "--bin",
  "l-ai-link",
  "--manifest-path",
  "link/Cargo.toml",
  "--target-dir",
  built,
);
cpSync(join(built, "release", link), join(out, link));

// 5. Compiled ahead, so that starting is fast also where the folder can't be written to.
execFileSync(
  python,
  ["-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", library],
  {
    cwd: tmpdir(),
    stdio: "inherit",
  },
);
writeFileSync(join(out, "VERSION"), JSON.parse(readFileSync(join(root, "package.json"), "utf8")).version);
rmSync(work, { recursive: true, force: true });
console.log(`The engine is ready in ${out}`);
