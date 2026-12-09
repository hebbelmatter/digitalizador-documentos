"""Pantalla de interconsultas: leer SIC escaneadas, revisar y agregarlas a la planilla.

Todo queda en la carpeta salida/interconsultas de este computador:
- planilla_trabajo.xlsx: la planilla que se va completando (se descarga con un botón)
- planilla_anterior_*.xlsx: respaldo cada vez que se sube otra planilla
Los documentos leídos y aún no agregados viven solo en la pantalla del navegador.
"""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_file

from .cargar import es_soportado
from .interconsulta import PRIORIZADORES, leer_sic
from .planilla_sic import PLANTILLA_VACIA, agregar_a_planilla, mes_actual

PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Interconsultas no pertinentes</title>
<style>
 :root{--bg:#f6f5f1;--card:#fff;--ink:#1d1d1b;--muted:#6b6a65;--line:#e4e2db;--acc:#1f5f8b;--ok:#2e7d4f;--warn:#b26a00;--err:#b3261e}
 *{box-sizing:border-box} body{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
 main{max-width:1280px;margin:0 auto;padding:24px 20px 60px}
 nav{display:flex;gap:18px;margin-bottom:18px;font-size:14px} nav a{color:var(--muted);text-decoration:none} nav a.act{color:var(--ink);font-weight:600}
 h1{font-size:22px;margin:0 0 4px} p.sub{color:var(--muted);margin:0 0 18px}
 .pasos{display:grid;grid-template-columns:1fr 2fr;gap:14px}
 .caja{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
 .caja h2{font-size:15px;margin:0 0 8px} .muted{color:var(--muted);font-size:13px}
 .zona{border:2px dashed var(--line);border-radius:10px;padding:26px;text-align:center;cursor:pointer}
 .zona.activa{border-color:var(--acc);background:#eef4f9} .zona.ocupada{opacity:.6;pointer-events:none}
 button{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);cursor:pointer}
 button.prim{background:var(--acc);border-color:var(--acc);color:#fff} button:disabled{opacity:.5;cursor:default}
 .estado{margin-top:10px;font-size:13px;color:var(--muted);white-space:pre-wrap}
 .tarjeta{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-top:14px;display:grid;grid-template-columns:minmax(260px,420px) 1fr;gap:16px}
 .tarjeta.falta{border-color:var(--warn);box-shadow:0 0 0 1px var(--warn) inset}
 .tarjeta img{width:100%;border:1px solid var(--line);border-radius:8px;background:#fafafa}
 .campos{display:grid;grid-template-columns:repeat(3,1fr);gap:8px 12px}
 .campos label{display:flex;flex-direction:column;font-size:12px;color:var(--muted)}
 .campos input{font:inherit;font-size:14px;color:var(--ink);padding:6px 8px;border:1px solid var(--line);border-radius:6px}
 .campos .ancho{grid-column:span 2}
 .prior{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:10px}
 .prior button{padding:6px 12px} .prior button.sel{background:var(--ok);border-color:var(--ok);color:#fff}
 .prior input{width:110px;padding:6px 8px;border:1px solid var(--line);border-radius:6px;font:inherit}
 .avisos{font-size:12px;color:var(--warn);margin-top:6px} .origen{font-size:12px;color:var(--muted)}
 .cab{display:flex;justify-content:space-between;align-items:center;gap:10px}
 .quitar{font-size:12px;padding:4px 8px;color:var(--err)}
 .barra{position:sticky;bottom:0;background:var(--bg);padding:12px 0;display:flex;gap:10px;align-items:center;border-top:1px solid var(--line);margin-top:18px}
 .ok{color:var(--ok)} .err{color:var(--err)}
</style></head><body><main>
<nav><a href="/interconsultas" class="act">Interconsultas no pertinentes</a><a href="/">Digitalizar documentos</a></nav>
<h1>Interconsultas no pertinentes</h1>
<p class="sub">Lee las SIC escaneadas y las agrega a la planilla. Todo se procesa en este computador.</p>
<div class="pasos">
 <div class="caja"><h2>1. Planilla</h2>
  <div id="pl-info" class="muted"></div>
  <p class="muted">Si ya tienes la planilla con filas anteriores, súbela para continuarla (no se repiten folios).</p>
  <button onclick="document.getElementById('pl').click()">Usar mi planilla…</button>
  <button onclick="location.href='/sic/planilla'">Descargar planilla</button>
  <input id="pl" type="file" accept=".xlsx" hidden>
 </div>
 <div class="caja"><h2>2. Interconsultas (PDF)</h2>
  <div class="zona" id="zona">Arrastra aquí los PDF de las interconsultas o <u>haz clic para elegir</u>
   <input id="archivos" type="file" multiple accept=".pdf,image/*" hidden></div>
  <div class="estado" id="estado"></div>
 </div>
</div>
<div id="lista"></div>
<div class="barra"><button class="prim" id="agregar" onclick="agregar()" disabled>Agregar a la planilla</button>
 <span id="resumen" class="muted"></span></div>
</main><script>
const PRIOR=__PRIOR__;
let items=[];
const $=id=>document.getElementById(id);
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
const zona=$('zona'),inp=$('archivos');
zona.onclick=()=>inp.click();
['dragenter','dragover'].forEach(e=>zona.addEventListener(e,ev=>{ev.preventDefault();zona.classList.add('activa')}));
['dragleave','drop'].forEach(e=>zona.addEventListener(e,ev=>{ev.preventDefault();zona.classList.remove('activa')}));
zona.addEventListener('drop',ev=>subir(ev.dataTransfer.files)); inp.onchange=()=>subir(inp.files);
$('pl').onchange=async()=>{const f=$('pl').files[0]; if(!f)return; const fd=new FormData(); fd.append('planilla',f);
  const j=await (await fetch('/sic/planilla',{method:'POST',body:fd})).json(); if(j.error)alert(j.error); info(); $('pl').value='';};
async function info(){const j=await (await fetch('/sic/info')).json();
  $('pl-info').innerHTML=`Usando: <b>${esc(j.planilla)}</b><br>Filas con datos: ${esc(j.filas)} · Mes que se registrará: <b>${esc(j.mes)}</b>`;}
async function subir(lista){
  zona.classList.add('ocupada'); const n=lista.length; let i=0;
  for(const f of lista){ i++; $('estado').textContent=`Leyendo ${i} de ${n}: ${f.name}…`;
    const fd=new FormData(); fd.append('archivo',f);
    try{const j=await (await fetch('/sic/leer',{method:'POST',body:fd})).json();
      if(j.error){$('estado').textContent+=`\\n✗ ${f.name}: ${j.error}`;continue;} items.push(j); pintar();}
    catch(e){$('estado').textContent+=`\\n✗ ${f.name}: ${e}`}
  }
  $('estado').textContent=`Listo: ${n} archivo(s) leído(s). Revisa cada tarjeta y confirma la indicación del priorizador.`;
  zona.classList.remove('ocupada'); inp.value='';
}
const CAMPOS=[['fecha_sic','Fecha SIC (AAAA-MM-DD)'],['folio','N° de folio'],['rut','RUT'],['nombre','Nombre','ancho'],['servicio','Servicio'],['destino','Destino','ancho'],['edad','Edad']];
function pintar(){
  $('lista').innerHTML=items.map((it,k)=>`<div class="tarjeta ${it.priorizador?'':'falta'}">
   <div>${it.recorte?`<img src="data:image/png;base64,${it.recorte}" alt="zona manuscrita">`:'<div class="muted">No se encontró la zona manuscrita</div>'}
     <div class="origen">${esc(it.archivo)}</div></div>
   <div><div class="cab"><b>${esc(it.nombre||'(sin nombre)')}</b><button class="quitar" onclick="quitar(${k})">Quitar</button></div>
    <div class="campos">${CAMPOS.map(([c,t,cl])=>`<label class="${cl||''}">${t}<input value="${esc(it[c]??'')}" oninput="items[${k}]['${c}']=this.value"></label>`).join('')}</div>
    <div class="prior">Indicación del priorizador:
     ${PRIOR.map(p=>`<button class="${it.priorizador===p?'sel':''}" onclick="prior(${k},'${p}')">${p}</button>`).join('')}
     <input placeholder="otra" value="${PRIOR.includes(it.priorizador)?'':esc(it.priorizador)}" onchange="prior(${k},this.value.trim().toUpperCase())">
     <span class="origen">${it.priorizador_origen==='manuscrito'?'leído del manuscrito: confirma con la imagen':it.priorizador_origen==='edad'?'sugerido por la edad (65+)':''}</span></div>
    ${it.avisos&&it.avisos.length?`<div class="avisos">⚠ ${it.avisos.map(esc).join(' · ')}</div>`:''}
   </div></div>`).join('');
  const faltan=items.filter(i=>!i.priorizador).length;
  $('agregar').disabled=!items.length;
  $('agregar').textContent=items.length?`Agregar ${items.length} a la planilla`:'Agregar a la planilla';
  $('resumen').textContent=items.length?(faltan?`${faltan} sin indicación del priorizador (quedarán con esa celda vacía)`:'Todo listo para agregar'):'';
}
function prior(k,p){items[k].priorizador=p;items[k].priorizador_origen='confirmado';
  items[k].avisos=(items[k].avisos||[]).filter(a=>!/priorizador/i.test(a));pintar();}
function quitar(k){items.splice(k,1);pintar();}
async function agregar(){
  $('agregar').disabled=true;
  const j=await (await fetch('/sic/agregar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})})).json();
  if(j.error){alert(j.error);$('agregar').disabled=false;return;}
  let msg=`<span class="ok">✓ ${j.agregadas} agregada(s)</span> ${Object.entries(j.por_hoja).map(([h,n])=>`(${esc(h)}: ${n})`).join(' ')}`;
  if(j.duplicadas.length)msg+=` · <span class="err">${j.duplicadas.length} ya estaban en la planilla: ${j.duplicadas.map(esc).join(', ')}</span>`;
  msg+=` · <a href="/sic/planilla">Descargar planilla</a>`;
  items=[];pintar();$('resumen').innerHTML=msg;info();
}
info();
</script></body></html>"""


def registrar(app: Flask, salida: Path, idioma: str, candado: threading.Lock) -> None:
    carpeta = salida / "interconsultas"
    carpeta.mkdir(parents=True, exist_ok=True)
    trabajo = carpeta / "planilla_trabajo.xlsx"
    meta = carpeta / "planilla_trabajo.json"

    def nombre_planilla() -> str:
        if meta.exists():
            try:
                return json.loads(meta.read_text(encoding="utf-8")).get("nombre", trabajo.name)
            except json.JSONDecodeError:
                pass
        return "plantilla vacía (SIC no pertinentes)"

    def bytes_planilla() -> bytes:
        return trabajo.read_bytes() if trabajo.exists() else PLANTILLA_VACIA.read_bytes()

    @app.get("/interconsultas")
    def pagina_sic():
        return PAGINA.replace("__PRIOR__", json.dumps(PRIORIZADORES))

    @app.get("/sic/info")
    def info_sic():
        from openpyxl import load_workbook
        import io

        filas = 0
        try:
            wb = load_workbook(io.BytesIO(bytes_planilla()), read_only=True)
            for ws in wb.worksheets:
                filas += sum(1 for r in ws.iter_rows(min_row=15, values_only=True) if any(v not in (None, " ", "") for v in r[:9]))
        except Exception:
            pass
        return jsonify(planilla=nombre_planilla(), filas=filas, mes=mes_actual())

    @app.post("/sic/planilla")
    def subir_planilla():
        archivo = request.files.get("planilla")
        if not archivo or not archivo.filename.lower().endswith(".xlsx"):
            return jsonify(error="Elige un archivo Excel .xlsx"), 400
        datos = archivo.read()
        try:
            agregar_a_planilla(datos, [])  # valida que tenga el encabezado esperado
        except Exception as e:
            return jsonify(error=f"La planilla no tiene el formato esperado: {e}"), 400
        if trabajo.exists():  # respaldo de la anterior
            trabajo.replace(carpeta / f"planilla_anterior_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
        trabajo.write_bytes(datos)
        meta.write_text(json.dumps({"nombre": archivo.filename}, ensure_ascii=False), encoding="utf-8")
        return jsonify(ok=True)

    @app.get("/sic/planilla")
    def descargar_planilla():
        import io

        nombre = Path(nombre_planilla()).stem if meta.exists() else "SIC_NO_PERTINENTES"
        return send_file(io.BytesIO(bytes_planilla()), as_attachment=True,
                         download_name=f"{nombre}_{datetime.now():%Y-%m-%d}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.post("/sic/leer")
    def leer():
        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename:
            return jsonify(error="No se recibió archivo"), 400
        nombre = Path(archivo.filename).name
        if not es_soportado(Path(nombre)):
            return jsonify(error="Formato no soportado"), 400
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / f"{uuid.uuid4().hex}{Path(nombre).suffix.lower()}"
            archivo.save(ruta)
            with candado:
                try:
                    datos = leer_sic(ruta, idioma=idioma)
                except Exception as e:
                    return jsonify(error=str(e)), 500
        datos.archivo = nombre
        d = datos.como_dict()
        d["recorte"] = base64.b64encode(datos.recorte_png).decode() if datos.recorte_png else ""
        return jsonify(d)

    @app.post("/sic/agregar")
    def agregar():
        items = (request.get_json(silent=True) or {}).get("items", [])
        for it in items:
            it.pop("recorte", None)
            try:
                it["edad"] = int(it["edad"]) if str(it.get("edad", "")).strip() else None
            except ValueError:
                it["edad"] = None
        try:
            nuevo, res = agregar_a_planilla(bytes_planilla(), items)
        except Exception as e:
            return jsonify(error=str(e)), 500
        trabajo.write_bytes(nuevo)
        if not meta.exists():
            meta.write_text(json.dumps({"nombre": "SIC_NO_PERTINENTES.xlsx"}), encoding="utf-8")
        return jsonify(agregadas=len(res.agregadas), por_hoja=res.por_hoja,
                       duplicadas=[f"{d['folio']} ({d['nombre']})" for d in res.duplicadas])
