import subprocess, sys, pathlib

subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "markdown"])

import markdown

md_path = pathlib.Path("reports/evaluation_report.md")
html_path = pathlib.Path("reports/evaluation_report.html")

md_text = md_path.read_text(encoding="utf-8")
html_body = markdown.markdown(md_text, extensions=["tables", "fenced_code"])

html_full = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Evaluation Report – PII Redaction Tool</title>
<style>
  @media print {{
    body {{ margin: 20px; }}
    pre {{ white-space: pre-wrap; word-break: break-all; }}
  }}
  body {{ font-family: Arial, sans-serif; font-size: 13px; margin: 40px auto; max-width: 900px; color: #222; line-height: 1.7; }}
  h1 {{ font-size: 24px; color: #1e3a8a; border-bottom: 2px solid #3b82f6; padding-bottom: 8px; }}
  h2 {{ font-size: 18px; color: #1e40af; margin-top: 32px; border-left: 4px solid #3b82f6; padding-left: 10px; }}
  h3 {{ font-size: 15px; color: #2563eb; }}
  table {{ border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 12px; }}
  th {{ background: #1e3a8a; color: white; padding: 8px 10px; text-align: left; }}
  td {{ border: 1px solid #cbd5e1; padding: 7px 10px; }}
  tr:nth-child(even) td {{ background: #f1f5f9; }}
  code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 3px; font-size: 11.5px; font-family: monospace; }}
  pre {{ background: #f8fafc; border: 1px solid #e2e8f0; padding: 14px; border-radius: 6px; font-size: 11px; overflow-x: auto; }}
  blockquote {{ border-left: 4px solid #3b82f6; margin: 0; padding-left: 16px; color: #475569; background: #f0f9ff; border-radius: 0 6px 6px 0; padding: 10px 16px; }}
  hr {{ border: none; border-top: 1px solid #e2e8f0; margin: 28px 0; }}
  a {{ color: #2563eb; }}
</style>
</head>
<body>
{html_body}
</body>
</html>"""

html_path.write_text(html_full, encoding="utf-8")
print(f"HTML saved to: {html_path.resolve()}")
print("Now open this file in Chrome/Edge and press Ctrl+P -> Save as PDF")
