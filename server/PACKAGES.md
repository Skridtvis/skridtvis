# The Python packages of the server

From `requirements.txt`. Each licence was read from the package itself as installed (its METADATA and licence file) on 2026-12-23, on macOS. The Linux files of numpy, pillow, cryptography and python-fcl carry other libraries inside; their licence files come with the packages and were not read one by one.

| Package | Version | Licence |
|---|---|---|
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| bm25s | 0.3.17 | MIT License |
| bricklayer-sdk | 0.1.0 | MIT AND CC-BY-2.0 AND CC-BY-4.0 |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| Cython | 3.3.2 | Apache-2.0 |
| DracoPy | 2.2.0 | Apache-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| mcp | 2.3.0 | MIT |
| mcp-types | 2.3.0 | MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| opentelemetry-api | 1.46.1 | Apache-2.0 |
| pillow | 13.0.0 | MIT-CMU |
| psutil | 7.2.2 | BSD-3-Clause |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| PyJWT | 2.15.1 | MIT |
| python-fcl | 0.7.0.11 | BSD |
| python-multipart | 0.0.34 | Apache-2.0 |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| sse-starlette | 4.0.1 | BSD-3-Clause |
| starlette | 1.10.0 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.57.0 | BSD-3-Clause |

None of them names the GPL, LGPL or AGPL as its own licence. The ready-made file of numpy carries the compiler's library libgfortran, under GPL-3.0-or-later with the GCC Runtime Library Exception; its licence text comes with the package. They are imported, not copied into the source of the server. Who hands on a container hands on these packages too, with their licence files, and the whole LDraw library.
