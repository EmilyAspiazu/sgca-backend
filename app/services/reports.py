from io import BytesIO
import re
from datetime import date
from app.repositories.db import transaction
from app.services.core import money, must, mora, params, mov_view, error, today

def report(kind,start,end,socio_id=None):
    if start>end: error(400,'Rango de fechas inválido')
    with transaction(False) as r:
        if kind=='libro-diario':
            rows=r.all('SELECT d.id,d.fecha,d.concepto,x.codigo,x.debe,x.haber FROM diario d JOIN detalles x ON x.diario_id=d.id WHERE SUBSTR(d.fecha,1,10) BETWEEN ? AND ? ORDER BY d.fecha,x.id',(start,end))
            return [{**x,'debe':money(x['debe']),'haber':money(x['haber'])} for x in rows]
        if kind=='historial-ahorros':
            if not socio_id: error(400,'Indique socio_id')
            c=must(r.one("SELECT * FROM cuentas WHERE socio_id=? AND tipo='AHORROS'",(socio_id,))); ms=r.all('SELECT * FROM movimientos WHERE cuenta_id=? AND SUBSTR(fecha,1,10) BETWEEN ? AND ? ORDER BY fecha',(c['id'],start,end)); return [mov_view(x) for x in ms]
        if kind=='cartera-creditos':
            p=params(r); rows=r.all("SELECT id,socio_id,estado,saldo FROM creditos WHERE estado IN ('VIGENTE','CANCELADO')")
            for x in rows:
                qs=r.all('SELECT * FROM cuotas WHERE credito_id=? AND fecha<? AND (capital>pagado_capital OR interes>pagado_interes)',(x['id'],today().isoformat())); x.update(saldo=money(x['saldo']),cuotas_vencidas=len(qs),dias_mora=max([(today()-date.fromisoformat(q['fecha'])).days for q in qs] or [0]),mora=money(sum(mora(q,p) for q in qs)))
            return rows
        if kind=='resumen-aportaciones':
            rows=r.all("SELECT s.id,s.nombres,s.apellidos,c.id AS cuenta_id FROM socios s JOIN cuentas c ON c.socio_id=s.id WHERE c.tipo='APORTACIONES'")
            out=[]; total=0
            for x in rows:
                last=r.one('SELECT saldo FROM movimientos WHERE cuenta_id=? AND SUBSTR(fecha,1,10)<=? ORDER BY fecha DESC,id DESC LIMIT 1',(x['cuenta_id'],end)); v=last['saldo'] if last else 0; total+=v; out.append({'socio_id':x['id'],'nombre':x['nombres']+' '+x['apellidos'],'saldo':money(v)})
            return out+[{'socio_id':'TOTAL','nombre':'Total acumulado','saldo':money(total)}]
        error(404,'Reporte no existe')

def pdf_table(title,rows):
    from reportlab.lib.pagesizes import landscape,A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer
    from reportlab.lib import colors
    from xml.sax.saxutils import escape
    b=BytesIO(); doc=SimpleDocTemplate(b,pagesize=landscape(A4),rightMargin=25,leftMargin=25,topMargin=35,bottomMargin=35); styles=getSampleStyleSheet(); body=styles['BodyText']; body.fontSize=8
    cols=list(rows[0]) if rows else ['Resultado']; vals=[[Paragraph(escape(str(k)),body) for k in cols]]
    vals.extend([[Paragraph(escape(str(row.get(k,''))),body) for k in cols] for row in rows] or [[Paragraph('Sin registros',body)]])
    tab=Table(vals,colWidths=[(landscape(A4)[0]-50)/len(cols)]*len(cols),repeatRows=1); tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#DCE9F3')),('GRID',(0,0),(-1,-1),.25,colors.grey),('VALIGN',(0,0),(-1,-1),'TOP')]))
    doc.build([Paragraph(escape(title),styles['Title']),Spacer(1,15),tab]); return b.getvalue()
IMPORTE=re.compile(r'^-?\d+\.\d{2}$')
def xlsx(rows):
    from openpyxl import Workbook
    w=Workbook(); s=w.active; s.title='SGCA'; cols=list(rows[0]) if rows else ['Resultado']; s.append(cols)
    for row in rows:
        vals=[row.get(k,'') for k in cols]; s.append(vals)
        for cell in s[s.max_row]:
            if cell.data_type=='f': cell.data_type='s'
            elif isinstance(cell.value,str) and IMPORTE.match(cell.value):
                # Importes como número para que Excel pueda sumarlos y ordenarlos.
                cell.value=float(cell.value); cell.number_format='#,##0.00'
    from openpyxl.styles import Font
    for c in s[1]: c.font=Font(bold=True)
    s.freeze_panes='A2'; b=BytesIO(); w.save(b); return b.getvalue()
def recibo(id):
    with transaction(False) as r:
        m=must(r.one('SELECT m.*,s.nombres,s.apellidos,c.numero FROM movimientos m JOIN cuentas c ON c.id=m.cuenta_id JOIN socios s ON s.id=c.socio_id WHERE m.id=?',(id,)))
        rows=[{'Campo':'No. comprobante','Valor':m['numero_comprobante']},{'Campo':'Referencia','Valor':m['diario_id']},{'Campo':'Socio','Valor':m['nombres']+' '+m['apellidos']},{'Campo':'Cuenta','Valor':m['numero']},{'Campo':'Fecha Ecuador','Valor':m['fecha']},{'Campo':'Operación','Valor':m['tipo']},{'Campo':'Monto USD','Valor':money(m['monto'])},{'Campo':'Saldo USD','Valor':money(m['saldo'])},{'Campo':'Firma','Valor':'________________________'}]
        return pdf_table('SGCA - Comprobante de movimiento',rows)
