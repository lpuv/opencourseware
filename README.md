# ocw-mcp

An MCP server that finds practice problems and exams from [MIT OpenCourseWare](https://ocw.mit.edu)
by topic, so Claude can pull extra practice for whatever a course is covering. Runs as a remote
(Streamable HTTP) server, so it works as a custom connector in claude.ai and the mobile apps.

Search goes through MIT Learn's public content file search; files come from ocw.mit.edu and are
cached on disk.

## Tools

| tool | what it does |
| --- | --- |
| `search_problems(topic, kind, limit)` | problem sets and/or exams about a topic, solution files left out (with a note when nothing matches) |
| `get_problem(id, pages, format)` | the file as text, page images, or the original PDF |
| `get_solution(id, format)` | the matching solution file, or the candidates when it can't tell |
| `list_course_problems(course_id)` | every problem set and exam in one course |

`format` is `auto` (text, or images for scanned PDFs), `text`, `images` (best for math, since
`pdftotext` mangles equations) or `pdf`.

## Running

```sh
nix run github:lpuv/opencourseware -- --port 18766
# or
uv run ocw-mcp --port 18766
```

It serves `http://127.0.0.1:<port>/mcp` and only binds localhost; put a reverse proxy in front of
it for remote access. Needs `pdftotext`, `pdftoppm` and `pdfinfo` (poppler) on `PATH`, which the
nix package wraps in.

## Development

```sh
uv sync
uv run pytest
uv run ruff check src tests
```

## License

Code is MIT. Course material fetched from OCW is © MIT and licensed
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); the server includes the
OCW link and license line with everything it returns.
