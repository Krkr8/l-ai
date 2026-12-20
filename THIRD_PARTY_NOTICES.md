# Third-party notices

L-Ai is MIT-licensed and contains or uses the work of others. Each keeps its own licence.

## In the app

| Project                                                                                                                                     | Used for                        | Licence                                                                         |
| ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- | ------------------------------------------------------------------------------- |
| [Python](https://www.python.org/), built by [python-build-standalone](https://github.com/astral-sh/python-build-standalone)                 | Runs the engine                 | PSF-2.0; the libraries inside it have their own licences                        |
| [Starlette](https://github.com/Kludex/starlette)                                                                                            | Web server                      | BSD-3-Clause                                                                    |
| [Uvicorn](https://github.com/Kludex/uvicorn)                                                                                                | Web server                      | BSD-3-Clause                                                                    |
| [AnyIO](https://github.com/agronholm/anyio)                                                                                                 | Web server                      | MIT                                                                             |
| [h11](https://github.com/python-hyper/h11)                                                                                                  | Web server                      | MIT                                                                             |
| [Click](https://github.com/pallets/click)                                                                                                   | Part of Uvicorn                 | BSD-3-Clause                                                                    |
| [idna](https://github.com/kjd/idna)                                                                                                         | Part of AnyIO                   | BSD-3-Clause                                                                    |
| [HTTPX2](https://github.com/pydantic/httpx2) and HTTPCore2                                                                                  | Talking to models               | BSD-3-Clause                                                                    |
| [truststore](https://github.com/sethmlarson/truststore)                                                                                     | The system's own certificates   | MIT                                                                             |
| [SecretStorage](https://github.com/mitya57/secretstorage)                                                                                   | The keyring on Linux            | BSD-3-Clause                                                                    |
| [Jeepney](https://gitlab.com/takluyver/jeepney)                                                                                             | Part of SecretStorage           | MIT                                                                             |
| [cryptography](https://github.com/pyca/cryptography)                                                                                        | Encrypting keys on Linux        | Apache-2.0 or BSD-3-Clause                                                      |
| [cffi](https://github.com/python-cffi/cffi) and [pycparser](https://github.com/eliben/pycparser)                                            | Part of cryptography            | MIT; BSD-3-Clause                                                               |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) with [PDFium](https://pdfium.googlesource.com/pdfium/)                             | Reading PDF files               | BSD-3-Clause or Apache-2.0; the libraries inside PDFium have their own licences |
| [React](https://github.com/facebook/react)                                                                                                  | The page                        | MIT                                                                             |
| [Radix Primitives](https://github.com/radix-ui/primitives)                                                                                  | Menus and dialogs               | MIT                                                                             |
| [Lucide](https://github.com/lucide-icons/lucide)                                                                                            | Icons                           | ISC                                                                             |
| [Marked](https://github.com/markedjs/marked)                                                                                                | Reading Markdown                | MIT                                                                             |
| [Remend](https://github.com/vercel/streamdown)                                                                                              | Markdown that is still arriving | Apache-2.0                                                                      |
| [highlight.js](https://github.com/highlightjs/highlight.js)                                                                                 | Colours in code                 | BSD-3-Clause                                                                    |
| [KaTeX](https://github.com/KaTeX/KaTeX) and its fonts                                                                                       | Formulas                        | MIT; fonts OFL-1.1                                                              |
| [Estedad](https://github.com/aminabedi68/Estedad)                                                                                           | The typeface                    | OFL-1.1                                                                         |
| [Vazirmatn](https://github.com/rastikerdar/vazirmatn)                                                                                       | The typeface of Arabic letters  | OFL-1.1                                                                         |
| [Commit Mono](https://github.com/eigilnikolajsen/commit-mono)                                                                               | The typeface of code            | OFL-1.1                                                                         |
| [Tauri](https://github.com/tauri-apps/tauri) and its plugins                                                                                | The window                      | MIT or Apache-2.0                                                               |
| [windows-rs](https://github.com/microsoft/windows-rs), [libc](https://github.com/rust-lang/libc), [serde](https://github.com/serde-rs/json) | The window                      | MIT or Apache-2.0                                                               |

## Fetched when a person asks for it

These are not part of the app. L-Ai downloads them from their makers, and checks that they are the expected files.

| Project                                                                                                             | Used for                          | Licence                                                            |
| ------------------------------------------------------------------------------------------------------------------- | --------------------------------- | ------------------------------------------------------------------ |
| [llama.cpp](https://github.com/ggml-org/llama.cpp)                                                                  | Runs model files on this computer | MIT; its CUDA download contains libraries under NVIDIA's own terms |
| [Qwen3.5](https://huggingface.co/Qwen) by Alibaba Cloud, as [GGUF files by Unsloth](https://huggingface.co/unsloth) | The suggested models              | Apache-2.0                                                         |

## Only for building and testing

Vite, TypeScript, Vitest, jsdom, Biome, Playwright, axe-core, uv, Ruff, mypy and pytest.
