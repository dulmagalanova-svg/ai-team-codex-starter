#!/usr/bin/env python3
"""Render the two self-contained lesson handouts without third-party packages."""

from __future__ import annotations

import html
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def inline(text: str) -> str:
    value = html.escape(text, quote=False)
    value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
    value = re.sub(
        r"(?<![\"'=])(https://[^\s<]+)",
        r'<a href="\1" target="_blank" rel="noopener">\1</a>',
        value,
    )
    return value


def markdown_body(text: str) -> str:
    lines = text.splitlines()
    output: list[str] = []
    index = 0
    code_number = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("```"):
            language = line[3:].strip()
            block: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                block.append(lines[index])
                index += 1
            code_number += 1
            target = f"lesson-code-{code_number:02d}"
            output.append(
                f'<button type="button" class="copy" data-copy="{target}">Копировать</button>'
                f'<pre id="{target}" data-language="{html.escape(language)}">'
                f"{html.escape(chr(10).join(block))}</pre>"
            )
        elif line.startswith("# "):
            output.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("## "):
            output.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("### "):
            output.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("| "):
            rows: list[list[str]] = []
            while index < len(lines) and lines[index].startswith("|"):
                rows.append([cell.strip() for cell in lines[index].strip("|").split("|")])
                index += 1
            index -= 1
            if len(rows) >= 2:
                output.append("<table><thead><tr>" + "".join(f"<th>{inline(cell)}</th>" for cell in rows[0]) + "</tr></thead><tbody>")
                for row in rows[2:]:
                    output.append("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>")
                output.append("</tbody></table>")
        elif re.match(r"^\d+\. ", line):
            items: list[str] = []
            while index < len(lines) and re.match(r"^\d+\. ", lines[index]):
                items.append(re.sub(r"^\d+\. ", "", lines[index]))
                index += 1
            index -= 1
            output.append("<ol>" + "".join(f"<li>{inline(item)}</li>" for item in items) + "</ol>")
        elif line.startswith("- "):
            items = []
            while index < len(lines) and lines[index].startswith("- "):
                items.append(lines[index][2:])
                index += 1
            index -= 1
            output.append("<ul>" + "".join(f"<li>{inline(item)}</li>" for item in items) + "</ul>")
        elif line.strip():
            paragraph = [line.strip()]
            index += 1
            while index < len(lines) and lines[index].strip() and not re.match(
                r"^(#{1,3} |```|\d+\. |- |\| )", lines[index]
            ):
                paragraph.append(lines[index].strip())
                index += 1
            index -= 1
            output.append(f"<p>{inline(' '.join(paragraph))}</p>")
        index += 1
    return "\n".join(output)


def render(source: Path, target: Path, label: str) -> None:
    body = markdown_body(source.read_text(encoding="utf-8"))
    document = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(label)}</title><style>
:root{{--ink:#171713;--gold:#f4c430;--paper:#fffdf7;--line:#e7dfc7;--muted:#6d685b}}
*{{box-sizing:border-box}}body{{margin:0;background:#f3f0e8;color:var(--ink);font:18px/1.58 Inter,Arial,sans-serif}}
main{{max-width:980px;margin:auto;background:#fff;min-height:100vh;padding:44px 58px 80px}}.hero{{background:#151511;color:#fff;border-radius:22px;padding:34px;margin-bottom:32px}}
.kick{{color:var(--gold);font-weight:800;text-transform:uppercase;letter-spacing:.08em;font-size:14px}}h1{{font-size:42px;line-height:1.08;margin:10px 0 16px}}h2{{font-size:29px;margin:42px 0 14px}}h3{{font-size:22px}}
p,li{{max-width:78ch}}code{{background:#f1eee3;padding:2px 6px;border-radius:6px}}pre{{clear:both;background:#151511;color:#fff;border-radius:14px;padding:20px;white-space:pre-wrap;overflow:auto;font:15px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}}
.copy{{display:block;margin:10px 0 6px auto;border:0;border-radius:9px;background:var(--gold);padding:8px 13px;font-weight:800;cursor:pointer}}.copy.done{{background:#dff4e5;color:#166534}}
table{{width:100%;border-collapse:collapse;margin:18px 0}}th,td{{border:1px solid var(--line);padding:13px;text-align:left;vertical-align:top}}th{{background:#171713;color:#fff}}a{{color:#705400;font-weight:700;overflow-wrap:anywhere}}
@media(max-width:720px){{main{{padding:20px 16px 50px}}.hero{{padding:24px}}h1{{font-size:33px}}table{{font-size:15px}}}}
</style></head><body><main><section class="hero"><div class="kick">{html.escape(label)}</div><h1>{html.escape(source.read_text(encoding='utf-8').splitlines()[0][2:])}</h1><p>Пошаговый конспект для записи экрана и самостоятельного прохождения.</p></section>{body}</main>
<script>(function(){{async function copyText(text){{if(navigator.clipboard&&window.isSecureContext){{await navigator.clipboard.writeText(text);return}}const field=document.createElement('textarea');field.value=text;field.setAttribute('readonly','');field.style.position='fixed';field.style.opacity='0';document.body.appendChild(field);field.select();const ok=document.execCommand('copy');field.remove();if(!ok)throw new Error('copy failed')}}document.querySelectorAll('button.copy[data-copy]').forEach(function(button){{button.addEventListener('click',async function(){{const target=document.getElementById(button.dataset.copy);if(!target)return;const original=button.textContent;try{{await copyText(target.innerText);button.textContent='Скопировано';button.classList.add('done')}}catch(error){{button.textContent='Скопируй вручную'}}setTimeout(function(){{button.textContent=original;button.classList.remove('done')}},1800)}})}})}})();</script></body></html>"""
    target.write_text(document, encoding="utf-8")


def main() -> None:
    render(ROOT / "LESSON-1-INSTALL.md", ROOT / "LESSON-1-INSTALL.html", "AI-маркетолог 24/7 · Урок 1")
    render(ROOT / "LESSON-2-CONTENT.md", ROOT / "LESSON-2-CONTENT.html", "AI-маркетолог 24/7 · Урок 2")


if __name__ == "__main__":
    main()
