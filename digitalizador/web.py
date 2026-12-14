"""Interfaz local en el navegador (solo en este computador: http://127.0.0.1:8765).
El navegador solo muestra la pantalla; los documentos no salen del equipo."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory
from urllib.parse import urlsplit
from werkzeug.utils import secure_filename

from .cargar import es_soportado
from .excel import generar_excel, leer_metadatos
from .procesador import Opciones, procesar_archivo
from . import web_sic

PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Digitalizador de documentos</title>
<style>
 :root{--bg:#f6f5f1;--card:#fff;--ink:#1d1d1b;--muted:#6b6a65;--line:#e4e2db;--acc:#1f5f8b;--ok:#2e7d4f;--warn:#b26a00;--err:#b3261e}
 *{box-sizing:border-box} body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
 main{max-width:1200px;margin:0 auto;padding:32px 20px}
 h1{font-size:22px;margin:0 0 4px} p.sub{color:var(--muted);margin:0 0 20px}
 .zona{border:2px dashed var(--line);background:var(--card);border-radius:12px;padding:36px;text-align:center;cursor:pointer;transition:.15s}
 .zona.activa{border-color:var(--acc);background:#eef4f9} .zona.ocupada{opacity:.6;pointer-events:none}
 .fila{display:flex;gap:12px;align-items:center;margin:14px 0;flex-wrap:wrap}
 input[type=text]{padding:8px 10px;border:1px solid var(--line);border-radius:8px;min-width:260px;font:inherit}
 label{color:var(--muted);font-size:14px}
 .estado{margin-top:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:none}
 .barra{height:8px;background:#e9e7e0;border-radius:4px;overflow:hidden;margin-top:8px}
 .barra>div{height:100%;width:0;background:var(--acc);transition:width .4s}
 #log{font:12px ui-monospace,Menlo,Consolas,monospace;color:var(--muted);white-space:pre-wrap;margin-top:10px}
 .err{color:var(--err)}
 .acciones{display:flex;gap:10px;margin-top:16px;flex-wrap:wrap}
 button{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);cursor:pointer}
 button.prim{background:var(--acc);border-color:var(--acc);color:#fff}
 table{width:100%;border-collapse:collapse;background:var(--card);border-radius:12px;overflow:hidden;margin-top:18px}
 th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left;font-size:14px;vertical-align:top}
 th{background:#efede7;font-weight:600} td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
 .bajo{color:var(--warn);font-weight:600} .ok{color:var(--ok)}
 a{color:var(--acc)}
</style></head><body><main>
<nav style="display:flex;gap:18px;margin-bottom:18px;font-size:14px"><a href="/interconsultas" style="color:var(--muted);text-decoration:none">Interconsultas no pertinentes</a><a href="/" style="color:var(--ink);font-weight:600;text-decoration:none">Digitalizar documentos</a></nav>
<h1>Digitalizador de documentos</h1>
<p class="sub">Todo se procesa en este computador; nada se envía a internet. Imágenes (JPG, PNG, HEIC, TIFF) o PDF.</p>
<div class="fila"><label for="post">Carpeta / nombre (opcional):</label>
<input id="post" type="text" placeholder="Si lo dejas vacío, se agrupa por RUT detectado"></div>
<div class="zona" id="zona">Arrastra aquí los documentos o <u>haz clic para elegir</u>
<input id="archivos" type="file" multiple accept="image/*,.pdf,.heic" hidden></div>
<div class="estado" id="estado"><b id="est-titulo"></b> <span id="est-detalle"></span>
<div class="barra"><div id="est-barra"></div></div></div>
<div id="log"></div>
<div class="acciones">
 <button class="prim" onclick="location.href='/resumen.xlsx'">Descargar Excel</button>
 <button onclick="fetch('/abrir-carpeta',{method:'POST'})">Abrir carpeta de resultados</button>
</div>
<table><thead><tr><th>Documento</th><th>Tipo</th><th>Nombre</th><th>RUT</th><th>Período</th>
<th>Pág.</th><th>Conf. OCR</th><th>PDF</th></tr></thead><tbody id="tabla"></tbody></table>
</main><script>
const zona=document.getElementById('zona'),inp=document.getElementById('archivos'),log=document.getElementById('log');
const est=document.getElementById('estado');
zona.onclick=()=>inp.click();
['dragenter','dragover'].forEach(e=>zona.addEventListener(e,ev=>{ev.preventDefault();zona.classList.add('activa')}));
['dragleave','drop'].forEach(e=>zona.addEventListener(e,ev=>{ev.preventDefault();zona.classList.remove('activa')}));
zona.addEventListener('drop',ev=>subir(ev.dataTransfer.files));
inp.onchange=()=>subir(inp.files);
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
let sondeo=null;
function seguir(nombre){
  est.style.display='block';document.getElementById('est-titulo').textContent='Procesando '+nombre;
  document.getElementById('est-detalle').textContent='';document.getElementById('est-barra').style.width='0';
  sondeo=setInterval(async()=>{try{const j=await (await fetch('/estado')).json();
    document.getElementById('est-detalle').textContent='· '+(j.mensaje||'');
    if(j.total)document.getElementById('est-barra').style.width=(100*j.actual/j.total)+'%';}catch(e){}},1500);
}
async function subir(lista){
  zona.classList.add('ocupada');
  for(const f of lista){
    seguir(f.name);
    const fd=new FormData();fd.append('archivo',f);fd.append('postulante',document.getElementById('post').value);
    try{const r=await fetch('/procesar',{method:'POST',body:fd});const j=await r.json();
      log.innerHTML+=(j.error?`<span class="err">✗ ${esc(f.name)}: ${esc(j.error)}</span>`:
        j.omitido?`• ${esc(f.name)}: ya estaba procesado`:`✓ ${esc(f.name)}`)+'\\n';}
    catch(e){log.innerHTML+=`<span class="err">✗ ${esc(e)}</span>\\n`}
    clearInterval(sondeo);est.style.display='none';cargar();
  }
  zona.classList.remove('ocupada');inp.value='';
}
async function cargar(){
  const filas=await (await fetch('/documentos')).json();
  document.getElementById('tabla').innerHTML=filas.reverse().map(f=>`<tr>
   <td>${esc(f.archivo)}</td><td>${esc(f.tipo_documento)}</td><td>${esc(f.nombre)}</td>
   <td class="n">${esc(f.rut)}</td><td class="n">${esc(f.fecha_min)}${f.fecha_max&&f.fecha_max!=f.fecha_min?' → '+esc(f.fecha_max):''}</td>
   <td class="n">${esc(f.paginas)}</td>
   <td class="n ${parseFloat(f.confianza_ocr)<60?'bajo':'ok'}">${esc(f.confianza_ocr)}</td>
   <td><a href="/archivo/${f.pdf.split('/').map(encodeURIComponent).join('/')}" target="_blank">abrir</a></td></tr>`).join('');
}
cargar();
</script></body></html>"""


def _abrir_en_sistema(ruta: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(ruta)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(ruta)])
    else:
        subprocess.Popen(["xdg-open", str(ruta)])


HOSTS_LOCALES = {"127.0.0.1", "localhost"}


def _proteger(app: Flask) -> None:
    """Medidas de seguridad del servidor local.

    - Solo acepta peticiones dirigidas a 127.0.0.1/localhost (evita "DNS rebinding").
    - Las peticiones que modifican algo (POST) deben venir de la propia página del
      programa (encabezado Origin/Referer); así otra página web abierta en el mismo
      navegador no puede enviarle órdenes (CSRF).
    - Cabeceras que impiden incrustar la página en otros sitios y cargar recursos externos.
    """

    @app.before_request
    def _verificar_origen():
        host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in HOSTS_LOCALES:
            abort(403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origen = request.headers.get("Origin") or request.headers.get("Referer") or ""
            if origen and origen != "null":
                # Debe ser exactamente la misma dirección y puerto que el programa.
                if urlsplit(origen).netloc.lower() != (request.host or "").lower():
                    abort(403)
            elif request.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                abort(403)

    @app.after_request
    def _cabeceras(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'",
        )
        if request.path.startswith(("/archivo/", "/sic/", "/documentos", "/estado")):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp


def crear_app(salida: Path, idioma: str = "spa+eng") -> Flask:
    salida = salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
    candado = threading.Lock()  # un documento a la vez
    _proteger(app)
    estado = {"mensaje": "", "actual": 0, "total": 0}

    def progreso(msg: str) -> None:
        estado["mensaje"] = msg.strip()
        if msg.startswith("Página "):
            try:
                partes = msg.split()[1:4]  # ["3", "de", "54"]
                estado["actual"], estado["total"] = int(partes[0]) - 1, int(partes[2])
            except (ValueError, IndexError):
                pass

    @app.get("/")
    def inicio():
        return PAGINA

    web_sic.registrar(app, salida, idioma, candado)

    @app.get("/estado")
    def ver_estado():
        return jsonify(estado)

    @app.post("/procesar")
    def procesar():
        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename:
            return jsonify(error="No se recibió archivo"), 400
        # secure_filename quita tildes y espacios; se conserva un nombre legible.
        nombre = Path(archivo.filename).name
        if not es_soportado(Path(nombre)):
            return jsonify(error=f"Formato no soportado: {nombre}"), 400
        nombre_tmp = secure_filename(nombre) or f"documento{Path(nombre).suffix.lower()}"
        postulante = (request.form.get("postulante") or "").strip() or None
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / Path(nombre).name
            try:
                archivo.save(ruta)
            except OSError:
                ruta = Path(tmp) / nombre_tmp
                archivo.save(ruta)
            with candado:
                estado.update(mensaje="Iniciando", actual=0, total=0)
                try:
                    fila = procesar_archivo(ruta, salida, Opciones(idioma=idioma, postulante=postulante), progreso)
                except Exception as e:
                    return jsonify(error=str(e)), 500
                finally:
                    estado.update(mensaje="", actual=0, total=0)
        return jsonify(fila or {"omitido": True})

    @app.get("/documentos")
    def documentos():
        filas = []
        for m in leer_metadatos(salida):
            filas.append({
                "archivo": Path(m.get("archivo_original", "")).name,
                "tipo_documento": m.get("tipo_documento", ""),
                "nombre": m.get("nombre", ""),
                "rut": m.get("rut", ""),
                "fecha_min": m.get("fecha_min", ""),
                "fecha_max": m.get("fecha_max", ""),
                "paginas": m.get("paginas", ""),
                "confianza_ocr": m.get("confianza_ocr", ""),
                "pdf": m["_pdf"],
            })
        return jsonify(filas)

    @app.get("/resumen.xlsx")
    def resumen():
        try:
            destino = generar_excel(salida)
        except Exception as e:
            return f"No se pudo generar el Excel: {e}", 500
        return send_from_directory(salida, destino.name, as_attachment=True)

    @app.post("/abrir-carpeta")
    def abrir_carpeta():
        _abrir_en_sistema(salida)
        return jsonify(ok=True)

    @app.get("/archivo/<path:ruta>")
    def archivo(ruta):
        ruta = ruta.replace("\\", "/")  # rutas antiguas guardadas con "\" en Windows
        if not (salida / ruta).is_file():
            abort(404)
        return send_from_directory(salida, ruta)  # impide salir de la carpeta de salida

    return app


def iniciar(salida: Path, puerto: int = 8765, idioma: str = "spa+eng", abrir: bool = True,
            pagina: str = "") -> None:
    app = crear_app(salida, idioma)
    url = f"http://127.0.0.1:{puerto}/{pagina.strip('/')}".rstrip("/")
    print(f"Digitalizador abierto en {url}")
    print(f"Resultados en: {salida.resolve()}")
    print("No cierres esta ventana mientras uses el programa (Ctrl+C para cerrar).")
    if abrir:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=puerto, debug=False)
