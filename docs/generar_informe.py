"""Convierte docs/informe.md en docs/informe.pdf (Markdown -> HTML -> PDF con Chrome sin interfaz).

Uso: python docs/generar_informe.py [--commit HASH] [--chrome RUTA]

{{COMMIT}} en informe.md se reemplaza por el hash dado (o por un aviso de pendiente).
"""
import os
import argparse
import shutil
import subprocess
import sys

import markdown

CARPETA = os.path.dirname(os.path.abspath(__file__))
CANDIDATOS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "",
    shutil.which("chromium-browser") or "",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

ESTILO = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: -apple-system, 'Helvetica Neue', Arial, sans-serif; font-size: 10.2pt;
       color: #191919; line-height: 1.42; }
h1 { font-size: 18pt; margin: 0 0 6px; }
h2 { font-size: 13pt; margin: 18px 0 6px; border-bottom: 1px solid #ccc; padding-bottom: 3px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 8.6pt; page-break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 3px 5px; vertical-align: top; }
th { background: #eef2f7; }
img { max-width: 100%; display: block; margin: 8px auto; page-break-inside: avoid; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.8pt; background: #f3f3f3; padding: 0 2px; }
p, li { text-align: justify; }
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", help="hash del commit evaluado (git rev-parse HEAD)")
    ap.add_argument("--chrome", help="ruta de Chrome/Chromium")
    args = ap.parse_args()
    commit = f"`{args.commit}`" if args.commit else "_[pendiente: hash final tras el push]_"
    with open(os.path.join(CARPETA, "informe.md"), encoding="utf-8") as f:
        texto = f.read().replace("{{COMMIT}}", commit)
    cuerpo = markdown.markdown(texto, extensions=["tables"])
    html = (f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Informe Práctica 04</title>"
            f"<style>{ESTILO}</style></head><body>{cuerpo}</body></html>")
    ruta_html = os.path.join(CARPETA, "informe.html")
    with open(ruta_html, "w", encoding="utf-8") as f:
        f.write(html)
    chrome = args.chrome or next((c for c in CANDIDATOS if c and os.path.exists(c)), None)
    if not chrome:
        sys.exit(f"No se encontró Chrome/Chromium. Abra {ruta_html} e imprima a PDF.")
    pdf = os.path.join(CARPETA, "informe.pdf")
    subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", "file://" + ruta_html], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(pdf)


if __name__ == "__main__":
    main()
