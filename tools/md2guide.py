#!/usr/bin/env python3
"""Turns a guide in Markdown (MOVE-SERVER.md, …) into the tick-off HTML version, styled like INSTALL-BOT.html.

    python3 tools/md2guide.py MOVE-SERVER.md wos-guide-move

"## Step N – Title" becomes a step with a "Mark as done" button; "> ✅ …" / "> 💡 …" / "> ⚠️ …" become the green,
tip and warning boxes; "<!-- done: … -->" is the message shown when every step is ticked."""
import html, re, sys
from pathlib import Path
import markdown

ROOT = Path(__file__).resolve().parent.parent


def build(md_path: Path, key: str) -> str:
    text = md_path.read_text(encoding="utf-8")
    done = re.search(r"<!-- done: (.*?) -->", text)
    text = re.sub(r"<!-- done: .*? -->\n?", "", text)
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    text = re.sub(r"^# .+\n", "", text, count=1, flags=re.M)
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    md = lambda t: markdown.markdown(t, extensions=["fenced_code", "tables", "sane_lists"])
    out, toc, n = [f"<h1>{html.escape(title)}</h1>", md(parts[0])], [], 0
    for i in range(1, len(parts), 2):
        head, body = parts[i].strip(), parts[i + 1]
        m = re.match(r"Step (\d+) [–-] (.+)", head)
        if not m:
            out.append(f"<h2>{html.escape(head)}</h2>" + md(body)); continue
        n = int(m.group(1)); sid = f"step{n}"
        toc.append(f'<a href="#{sid}">{n}. {html.escape(m.group(2))}</a>')
        out.append(f'<section class="step" id="{sid}"><h2><span class="num">{n}</span><span class="t">{html.escape(m.group(2))}</span>'
                   f'<button class="donebtn" type="button">Mark as done</button></h2><div class="body">\n{md(body)}\n'
                   f'<div class="next"><button type="button">Done – next step ↓</button></div></div></section>')
    body = "\n".join(out)
    body = body.replace("<blockquote>\n<p>✅", '<blockquote class="ok">\n<p>✅').replace("<blockquote>\n<p>💡", '<blockquote class="tip">\n<p>💡') \
               .replace("<blockquote>\n<p>⚠️", '<blockquote class="warn">\n<p>⚠️')
    first = body.find('<section class="step"')
    if toc and first > 0:
        body = body[:first] + '<nav class="toc">' + "".join(toc) + "</nav>" + body[first:]
    body += f'\n<div class="done-all">{html.escape(done.group(1)) if done else "🎉 All steps done!"}</div>'
    tpl = (ROOT / "INSTALL-BOT.html").read_text(encoding="utf-8")
    head = tpl[:tpl.find("<body")]
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(title)}</title>", head, flags=re.S)
    script = tpl[tpl.find("<script>\n(function"):]
    top = (f'<body data-key="{key}">\n<div class="top"><div class="top-in"><b>{html.escape(title)}</b><span class="count"></span>'
           '<button class="reset" type="button">Start over</button></div><div class="bar"><i></i></div></div>\n<main>')
    return head + top + body + "</main>\n\n" + script


if __name__ == "__main__":
    src = Path(sys.argv[1]); key = sys.argv[2] if len(sys.argv) > 2 else "wos-guide-" + src.stem.lower()
    src.with_suffix(".html").write_text(build(src, key), encoding="utf-8")
    print("wrote", src.with_suffix(".html"))
