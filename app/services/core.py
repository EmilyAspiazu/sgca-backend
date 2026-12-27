"""Servicios del SGCA: reglas de negocio, transacciones y auditoría."""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
import calendar, hashlib, hmac, json, os, secrets, uuid
from fastapi import HTTPException
from app.repositories.db import transaction, init_db

D=Decimal
CUENTAS_CONTROLADAS={'1.2.01','2.1.01','3.1.01'}

def error(code,msg): raise HTTPException(code,msg)
def uid(): return uuid.uuid4().hex
def now(): return datetime.now(ZoneInfo("America/Guayaquil")).isoformat()
def today(): return datetime.now(ZoneInfo("America/Guayaquil")).date()
def cents(x):
    """Convierte un importe a centavos enteros con redondeo half-up.

    >>> cents('10.50')
    1050
    >>> cents('1.005'), cents('1.004')
    (101, 100)
    """
    return int((D(str(x))*100).quantize(D('1'),rounding=ROUND_HALF_UP))
def money(n):
    """Convierte centavos a texto con dos decimales.

    >>> money(1050), money(5), money(-125)
    ('10.50', '0.05', '-1.25')
    """
    return f'{D(n)/100:.2f}'
def digest(t): return hashlib.sha256(t.encode()).hexdigest()
def password_hash(p):
    salt=secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()
def password_ok(p,h):
    salt, value=h.split(':'); return hmac.compare_digest(value,hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex())
def validate_cedula(c):
    if len(c)!=10 or not c.isascii() or not c.isdigit() or not 1<=int(c[:2])<=24 or int(c[2])>5: error(400,'Cédula inválida')
    total=sum((n*2-9 if n*2>9 else n*2) if i%2==0 else n for i,n in enumerate(map(int,c[:9])))
    if (10-total%10)%10!=int(c[-1]): error(400,'Cédula inválida')
def email(s):
    if '@' not in s or '.' not in s.split('@')[-1] or ' ' in s: error(400,'Correo inválido')
def must(row,msg='Registro no encontrado'):
    if row is None: error(404,msg)
    return row
def audit(r,u,action,entity,id,previous=None):
    r.insert('bitacora',id=uid(),usuario_id=u['id'] if u else None,accion=action,entidad=entity,registro_id=id,anterior=json.dumps(previous,default=str,ensure_ascii=False) if previous is not None else None,fecha=now())
def safe_user(u): return {k:v for k,v in u.items() if k not in ('password','fallos')}
def params(r): return {x['clave']:x['valor'] for x in r.all('SELECT * FROM parametros')}
def bootstrap():
    init_db()
    with transaction() as r:
        if not r.one('SELECT id FROM usuarios LIMIT 1'):
            pw=os.getenv('ADMIN_PASSWORD','')
            if len(pw)<10: raise RuntimeError('Defina ADMIN_PASSWORD con al menos 10 caracteres para iniciar.')
            r.insert('usuarios',id=uid(),cedula='9999999999',nombre='Administrador inicial',correo='admin@sgca.local',username='admin',password=password_hash(pw),rol='Administrador',activo=1,fallos=0)
        r.execute("INSERT INTO secuencias(nombre,valor) VALUES ('comprobante',0) ON CONFLICT(nombre) DO NOTHING")
        defaults={'nombre':'Caja de Ahorros DEMO','ruc':'0000000000000','tasa_credito':'12','tasa_ahorro':'0','tasa_mora':'0.05','aporte_minimo':'10','credito_maximo':'10000'}
        for k,v in defaults.items(): r.execute('INSERT INTO parametros(clave,valor) VALUES (?,?) ON CONFLICT(clave) DO NOTHING',(k,v))
        for c,n,t in [('1.1.01','Caja','activo'),('1.2.01','Cartera de créditos','activo'),('2.1.01','Ahorros de socios','pasivo'),('3.1.01','Aportaciones','patrimonio'),('4.1.01','Intereses de crédito','ingreso'),('4.1.02','Mora','ingreso'),('4.2.01','Otros ingresos','ingreso'),('5.1.01','Otros egresos','gasto')]:
            r.execute('INSERT INTO plan(codigo,nombre,tipo,nivel) VALUES (?,?,?,?) ON CONFLICT(codigo) DO NOTHING',(c,n,t,len(c.split('.'))))

def login(data):
    fail=None; result=None
    with transaction() as r:
        u=r.one('SELECT * FROM usuarios WHERE username=?',(data.username,))
        if not u: fail='Credenciales inválidas'
        else:
            u=r.locked('usuarios',u['id'])
            if not u['activo'] or u['fallos']>=5: fail='Cuenta bloqueada o desactivada'
            elif not password_ok(data.password,u['password']):
                r.update('usuarios',u['id'],fallos=u['fallos']+1); fail='Credenciales inválidas'
            else:
                t=secrets.token_urlsafe(32); r.update('usuarios',u['id'],fallos=0)
                r.insert('sesiones',token=digest(t),usuario_id=u['id'],ultima=now()); result={'access_token':t,'token_type':'bearer','rol':u['rol']}
    if fail: error(401,fail)
    return result

def auth(token):
    with transaction() as r:
        session=r.one('SELECT * FROM sesiones WHERE token=?',(digest(token),))
        if not session or datetime.now(timezone.utc)-datetime.fromisoformat(session['ultima'])>=timedelta(minutes=15): error(401,'Sesión inválida o expirada')
        u=r.one('SELECT * FROM usuarios WHERE id=?',(session['usuario_id'],))
        if not u or not u['activo'] or u['fallos']>=5: error(401,'Usuario no habilitado')
        r.execute('UPDATE sesiones SET ultima=? WHERE token=?',(now(),digest(token))); return safe_user(u)

def logout(token):
    with transaction() as r: r.execute('DELETE FROM sesiones WHERE token=?',(digest(token),))
    return {'mensaje':'Sesión cerrada'}

def create_user(data,u):
    validate_cedula(data.cedula); email(data.correo)
    with transaction() as r:
        if r.one('SELECT id FROM usuarios WHERE cedula=? OR correo=? OR username=?',(data.cedula,data.correo,data.username)): error(409,'Usuario, correo o cédula duplicado')
        id=uid(); r.insert('usuarios',id=id,**data.model_dump(exclude={'password'}),password=password_hash(data.password),activo=1,fallos=0); audit(r,u,'CREAR','usuarios',id)
        return safe_user(r.one('SELECT * FROM usuarios WHERE id=?',(id,)))
def edit_user(id,data,u):
    with transaction() as r:
        old=must(r.locked('usuarios',id)); changes=data.model_dump(exclude_none=True)
        if 'correo' in changes: email(changes['correo'])
        if 'password' in changes: changes['password']=password_hash(changes['password']); changes['fallos']=0
        if 'activo' in changes: changes['activo']=int(changes['activo']); changes['fallos']=0
        if changes: r.update('usuarios',id,**changes); audit(r,u,'MODIFICAR','usuarios',id,safe_user(old))
        return safe_user(r.one('SELECT * FROM usuarios WHERE id=?',(id,)))
def set_params(data,u):
    with transaction() as r:
        old=params(r)
        for k,v in data.model_dump().items(): r.execute('INSERT INTO parametros(clave,valor) VALUES (?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor',(k,str(v)))
        audit(r,u,'MODIFICAR','parametros','general',old); return params(r)
def add_plan(data,u):
    with transaction() as r:
        if r.one('SELECT codigo FROM plan WHERE codigo=?',(data.codigo,)): error(409,'Código ya existe')
        if data.nivel!=len(data.codigo.split('.')): error(400,'Nivel no coincide con código')
        r.insert('plan',**data.model_dump()); audit(r,u,'CREAR','plan',data.codigo); return data.model_dump()
def create_socio(data,u):
    validate_cedula(data.cedula); email(data.correo)
    if data.nacimiento>=today() or data.ingreso>today(): error(400,'Fechas inválidas')
    with transaction() as r:
        if r.one('SELECT id FROM socios WHERE cedula=?',(data.cedula,)): error(409,'Cédula registrada')
        id=uid(); info=data.model_dump(mode='json'); r.insert('socios',id=id,**info,estado='Activo'); audit(r,u,'CREAR','socios',id)
        cs=[]
        for tipo,prefix in [('AHORROS','AH'),('APORTACIONES','AP')]:
            cid=uid(); n=prefix+'-'+cid[:12].upper(); r.insert('cuentas',id=cid,socio_id=id,numero=n,tipo=tipo,saldo=0); audit(r,u,'CREAR','cuentas',cid); cs.append({'id':cid,'numero':n,'tipo':tipo,'saldo':'0.00'})
        return {'id':id,**info,'estado':'Activo','cuentas':cs}
def cambio_estado(id,data,u):
    with transaction() as r:
        s=must(r.locked('socios',id)); r.update('socios',id,estado=data.estado,motivo=data.motivo,cambio=now()); audit(r,u,'MODIFICAR','socios',id,s); return r.one('SELECT * FROM socios WHERE id=?',(id,))
def add_tipo(data,u):
    with transaction() as r:
        if r.one('SELECT id FROM tipos_aporte WHERE nombre=?',(data.nombre,)): error(409,'Tipo ya existe')
        id=uid(); r.insert('tipos_aporte',id=id,nombre=data.nombre,monto=cents(data.monto),periodicidad=data.periodicidad); audit(r,u,'CREAR','tipos_aporte',id); return {'id':id,**data.model_dump(mode='json')}

def journal(r,u,t,concept,m,respaldo,entries,cuenta=None,credito=None,reverso=None):
    if sum(x[1] for x in entries)!=sum(x[2] for x in entries): error(500,'Asiento no balanceado')
    if r.one('SELECT id FROM cierres WHERE fecha=?',(today().isoformat(),)): error(409,'La caja ya fue cerrada hoy')
    id=uid(); r.insert('diario',id=id,fecha=now(),tipo=t,concepto=concept,monto=m,usuario_id=u['id'],respaldo=respaldo,reverso_de=reverso,cuenta_id=cuenta,credito_id=credito)
    for code,debe,haber in entries:
        must(r.one('SELECT codigo FROM plan WHERE codigo=?',(code,)),'Cuenta contable no existe'); r.insert('detalles',id=uid(),diario_id=id,codigo=code,debe=debe,haber=haber)
    audit(r,u,'CREAR','diario',id); return id

def next_receipt(r):
    r.execute("UPDATE secuencias SET valor=valor+1 WHERE nombre='comprobante'")
    return r.one("SELECT valor FROM secuencias WHERE nombre='comprobante'")['valor']

def movimiento(data,u):
    m=cents(data.monto)
    with transaction() as r:
        initial=must(r.one('SELECT * FROM cuentas WHERE numero=?',(data.numero_cuenta,)),'Cuenta no existe')
        s=must(r.locked('socios',initial['socio_id'])); c=must(r.locked('cuentas',initial['id'])); bal=c['saldo']
        if data.tipo=='DEPOSITO' and s['estado']!='Activo': error(409,'Socio no activo')
        if c['tipo']=='APORTACIONES':
            if data.tipo=='DEPOSITO':
                if not data.tipo_aporte_id: error(400,'Debe indicar tipo de aportación')
                must(r.one('SELECT id FROM tipos_aporte WHERE id=?',(data.tipo_aporte_id,)),'Tipo de aporte no existe')
            else:
                if s['estado']!='Retirado' or r.one("SELECT id FROM creditos WHERE socio_id=? AND estado IN ('SOLICITADO','APROBADO','VIGENTE')",(s['id'],)): error(409,'Retiro de aportaciones no permitido')
        elif data.tipo_aporte_id: error(400,'Tipo de aportación no válido para ahorros')
        deposit=data.tipo=='DEPOSITO'; new=bal+m if deposit else bal-m
        if new<0: error(409,'Saldo insuficiente')
        code='2.1.01' if c['tipo']=='AHORROS' else '3.1.01'; entries=[('1.1.01',m,0),(code,0,m)] if deposit else [('1.1.01',0,m),(code,m,0)]
        jid=journal(r,u,'INGRESO' if deposit else 'EGRESO',data.tipo+' '+c['tipo'],m,data.respaldo,entries,cuenta=c['id'])
        id=uid(); r.update('cuentas',c['id'],saldo=new); r.insert('movimientos',id=id,numero_comprobante=next_receipt(r),cuenta_id=c['id'],tipo=data.tipo,monto=m,saldo=new,fecha=now(),usuario_id=u['id'],tipo_aporte_id=data.tipo_aporte_id,diario_id=jid); audit(r,u,'MODIFICAR','cuentas',c['id'],{'saldo':bal}); audit(r,u,'CREAR','movimientos',id)
        return {'id':id,'comprobante':jid,'numeroCuenta':c['numero'],'tipo':data.tipo,'monto':money(m),'saldo':money(new)}
def mov_view(m): return {'fecha':m['fecha'],'tipo':m['tipo'],'monto':money(m['monto']),'saldo':money(m['saldo']),'id':m['id']}
def consulta(cedula,numero):
    validate_cedula(cedula)
    if not (numero.startswith(('AH-','AP-')) and len(numero)>3 and len(numero)<=30): error(400,'Número de cuenta inválido')
    with transaction(False) as r:
        c=must(r.one('SELECT c.*,s.cedula,s.nombres,s.apellidos FROM cuentas c JOIN socios s ON s.id=c.socio_id WHERE c.numero=? AND s.cedula=?',(numero,cedula)),'Cuenta no pertenece a la cédula o no existe')
        ms=r.all('SELECT * FROM movimientos WHERE cuenta_id=? ORDER BY fecha DESC,id DESC LIMIT 3',(c['id'],))
        return {'cedula':cedula,'nombreSocio':c['nombres']+' '+c['apellidos'],'numeroCuenta':numero,'saldoActual':money(c['saldo']),'movimientos':[mov_view(m) for m in ms]}

def addmonths(dt,i):
    """Suma meses y ajusta el día cuando el mes destino es más corto.

    >>> addmonths(date(2026, 1, 31), 1)
    datetime.date(2026, 2, 28)
    """
    y=dt.year+(dt.month-1+i)//12; m=(dt.month-1+i)%12+1; return date(y,m,min(dt.day,calendar.monthrange(y,m)[1]))
def amortizacion(m,plazo,tasa,metodo,inicio):
    tasa=D(tasa)/1200; balance=m; rows=[]; n=D(plazo)
    cuota=(D(m)*tasa/(1-(1+tasa)**(-plazo))) if tasa else D(m)/n
    for i in range(1,plazo+1):
        interes=int((D(balance)*tasa).quantize(D('1'),rounding=ROUND_HALF_UP))
        cap=balance if i==plazo else min(balance,max(0,int((D(m)/n if metodo=='ALEMAN' else cuota-interes).quantize(D('1'),rounding=ROUND_HALF_UP))))
        balance-=cap; rows.append((i,addmonths(inicio,i).isoformat(),cap,interes,balance))
    return rows

def mora(q,p):
    days=max(0,(today()-date.fromisoformat(q['fecha'])).days)
    outstanding=q['capital']-q['pagado_capital']+q['interes']-q['pagado_interes']
    return max(0,int((D(outstanding)*D(p['tasa_mora'])*days/100).quantize(D('1'),rounding=ROUND_HALF_UP))-q['pagado_mora'])
def solicitar(data,u):
    with transaction() as r:
        s=must(r.locked('socios',data.socio_id)); p=params(r)
        if s['estado']!='Activo' or data.monto>D(p['credito_maximo']): error(409,'Socio no activo o monto excede máximo')
        if r.one("SELECT q.id FROM cuotas q JOIN creditos c ON c.id=q.credito_id WHERE c.socio_id=? AND c.estado='VIGENTE' AND q.fecha<? AND (q.capital>q.pagado_capital OR q.interes>q.pagado_interes)",(s['id'],today().isoformat())): error(409,'Socio con crédito en mora')
        id=uid(); m=cents(data.monto); r.insert('creditos',id=id,socio_id=s['id'],monto=m,saldo=m,plazo=data.plazo,destino=data.destino,garante=data.garante,metodo=data.metodo,tasa=p['tasa_credito'],estado='SOLICITADO',fecha=now()); audit(r,u,'CREAR','creditos',id); return {'id':id,'estado':'SOLICITADO','monto':money(m)}
def decision(id,data,u):
    with transaction() as r:
        c=must(r.locked('creditos',id));
        if c['estado']!='SOLICITADO': error(409,'Solo se deciden solicitudes')
        st='APROBADO' if data.aprobado else 'RECHAZADO'; r.update('creditos',id,estado=st,decision_usuario=u['id'],decision_fecha=now(),observacion=data.observacion); audit(r,u,'MODIFICAR','creditos',id,c); return {'id':id,'estado':st}
def tabla(id):
    with transaction(False) as r:
        c=must(r.one('SELECT * FROM creditos WHERE id=?',(id,))); qs=r.all('SELECT * FROM cuotas WHERE credito_id=? ORDER BY numero',(id,))
        if not qs: qs=[{'numero':n,'fecha':f,'capital':a,'interes':i,'saldo':s,'pagado_capital':0,'pagado_interes':0,'pagado_mora':0} for n,f,a,i,s in amortizacion(c['monto'],c['plazo'],c['tasa'],c['metodo'],today())]
        p=params(r); return [{**q,'capital':money(q['capital']),'interes':money(q['interes']),'cuota':money(q['capital']+q['interes']),'saldo':money(q['saldo']),'pagado_capital':money(q['pagado_capital']),'pagado_interes':money(q['pagado_interes']),'pagado_mora':money(q['pagado_mora']),'mora':money(mora(q,p))} for q in qs]
def entregar(id,data,u):
    with transaction() as r:
        c=must(r.locked('creditos',id))
        if c['estado']!='APROBADO': error(409,'Crédito no aprobado')
        m=c['monto']; jid=journal(r,u,'EGRESO','Entrega de crédito',m,data.respaldo,[('1.2.01',m,0),('1.1.01',0,m)],credito=id)
        for n,f,a,i,s in amortizacion(m,c['plazo'],c['tasa'],c['metodo'],today()):
            r.insert('cuotas',id=uid(),credito_id=id,numero=n,fecha=f,capital=a,interes=i,saldo=s)
        r.update('creditos',id,estado='VIGENTE'); audit(r,u,'MODIFICAR','creditos',id,c); return {'id':id,'estado':'VIGENTE','diario':jid}
def pagar(id,data,u):
    with transaction() as r:
        c=must(r.locked('creditos',id)); q=must(r.locked('cuotas',data.cuota_id));
        if q['credito_id']!=id or c['estado']!='VIGENTE': error(409,'Cuota o crédito inválido')
        # RF-22: las cuotas se pagan en orden; no se acepta pagar una cuota si hay anteriores pendientes.
        anterior=r.one('SELECT numero FROM cuotas WHERE credito_id=? AND numero<? AND (capital>pagado_capital OR interes>pagado_interes) ORDER BY numero LIMIT 1',(id,q['numero']))
        if anterior: error(409,f"Debe pagar primero la cuota {anterior['numero']}")
        m=cents(data.monto); pm=mora(q,params(r)); pi=q['interes']-q['pagado_interes']; pc=q['capital']-q['pagado_capital']
        if m>pm+pi+pc: error(400,'Monto excede valor pendiente de la cuota')
        a=min(m,pm); b=min(m-a,pi); d=m-a-b
        entries=[('1.1.01',m,0)]+[(k,0,v) for k,v in [('4.1.02',a),('4.1.01',b),('1.2.01',d)] if v]
        jid=journal(r,u,'INGRESO','Pago de cuota',m,data.respaldo,entries,credito=id); r.insert('pagos',diario_id=jid,cuota_id=q['id'],capital=d,interes=b,mora=a)
        r.update('cuotas',q['id'],pagado_mora=q['pagado_mora']+a,pagado_interes=q['pagado_interes']+b,pagado_capital=q['pagado_capital']+d); audit(r,u,'MODIFICAR','cuotas',q['id'],q)
        rem=c['saldo']-d; pending=r.one('SELECT id FROM cuotas WHERE credito_id=? AND (capital>pagado_capital OR interes>pagado_interes)',(id,)); st='VIGENTE' if pending else 'CANCELADO'; r.update('creditos',id,saldo=rem,estado=st); audit(r,u,'MODIFICAR','creditos',id,c); return {'diario':jid,'mora':money(a),'interes':money(b),'capital':money(d),'saldo':money(rem),'estado':st}

def caja(data,u):
    with transaction() as r:
        m=cents(data.monto); k=data.codigo_contraparte
        if k=='1.1.01': error(400,'Contrapartida no puede ser Caja')
        # Las cuentas de cartera, ahorros y aportaciones solo se mueven desde sus módulos;
        # usarlas aquí descuadraría la contabilidad con los saldos de socios y créditos.
        if k in CUENTAS_CONTROLADAS: error(400,'Contrapartida reservada: use el módulo de ahorros, aportaciones o créditos')
        entries=[('1.1.01',m,0),(k,0,m)] if data.tipo=='INGRESO' else [('1.1.01',0,m),(k,m,0)]
        id=journal(r,u,data.tipo,data.concepto,m,data.respaldo,entries); return {'id':id,'monto':money(m)}
def reversar(id,u):
    with transaction() as r:
        d=must(r.locked('diario',id));
        if d['reverso_de'] or r.one('SELECT id FROM diario WHERE reverso_de=?',(id,)): error(409,'Transacción ya revertida o es un reverso')
        entries=[(x['codigo'],x['haber'],x['debe']) for x in r.all('SELECT * FROM detalles WHERE diario_id=?',(id,))]
        jid=journal(r,u,'EGRESO' if d['tipo']=='INGRESO' else 'INGRESO','REVERSO '+d['concepto'],d['monto'],'REV-'+id,entries,cuenta=d['cuenta_id'],credito=d['credito_id'],reverso=id)
        if d['cuenta_id']:
            c=must(r.locked('cuentas',d['cuenta_id'])); new=c['saldo']+(-d['monto'] if d['tipo']=='INGRESO' else d['monto'])
            if new<0: error(409,'No hay saldo para reversar')
            r.update('cuentas',c['id'],saldo=new); mid=uid(); r.insert('movimientos',id=mid,numero_comprobante=next_receipt(r),cuenta_id=c['id'],tipo='REVERSO',monto=d['monto'],saldo=new,fecha=now(),usuario_id=u['id'],diario_id=jid); audit(r,u,'MODIFICAR','cuentas',c['id'],c); audit(r,u,'CREAR','movimientos',mid)
        if d['credito_id']:
            c=must(r.locked('creditos',d['credito_id'])); p=r.one('SELECT * FROM pagos WHERE diario_id=?',(id,))
            if p:
                q=must(r.locked('cuotas',p['cuota_id'])); r.update('cuotas',q['id'],pagado_capital=q['pagado_capital']-p['capital'],pagado_interes=q['pagado_interes']-p['interes'],pagado_mora=q['pagado_mora']-p['mora']); audit(r,u,'MODIFICAR','cuotas',q['id'],q); r.update('creditos',c['id'],saldo=c['saldo']+p['capital'],estado='VIGENTE')
            else:
                if r.one('SELECT p.diario_id FROM pagos p JOIN cuotas q ON q.id=p.cuota_id WHERE q.credito_id=?',(c['id'],)): error(409,'No se puede revertir desembolso con pagos registrados')
                r.execute('DELETE FROM cuotas WHERE credito_id=?',(c['id'],)); r.update('creditos',c['id'],estado='APROBADO')
            audit(r,u,'MODIFICAR','creditos',c['id'],c)
        audit(r,u,'ANULAR','diario',id,d); return {'id':jid,'reverso_de':id}
def cierre(data,u):
    with transaction() as r:
        f=today().isoformat();
        if r.one('SELECT id FROM cierres WHERE fecha=?',(f,)): error(409,'Ya existe cierre para hoy')
        cal=r.one("SELECT COALESCE(SUM(debe-haber),0) AS total FROM detalles WHERE codigo='1.1.01'")['total']; con=cents(data.contado); id=uid(); r.insert('cierres',id=id,fecha=f,contado=con,calculado=cal,diferencia=con-cal,usuario_id=u['id']); audit(r,u,'CREAR','cierres',id); return {'id':id,'contado':money(con),'calculado':money(cal),'diferencia':money(con-cal)}

# Consultas de lectura para mantener controladores sin acceso a persistencia.
def list_users():
    with transaction(False) as r: return [safe_user(x) for x in r.all('SELECT * FROM usuarios ORDER BY username')]
def get_params():
    with transaction(False) as r: return params(r)
def list_plan():
    with transaction(False) as r: return r.all('SELECT * FROM plan ORDER BY codigo')
def list_audit():
    with transaction(False) as r: return r.all('SELECT * FROM bitacora ORDER BY fecha DESC LIMIT 500')
def find_socios(q):
    with transaction(False) as r: return r.all('SELECT * FROM socios WHERE cedula LIKE ? OR LOWER(nombres) LIKE ? OR LOWER(apellidos) LIKE ? ORDER BY apellidos LIMIT 100',('%'+q+'%','%'+q.lower()+'%','%'+q.lower()+'%'))
def list_cuentas(id):
    with transaction(False) as r:
        must(r.one('SELECT id FROM socios WHERE id=?',(id,))); return [{**c,'saldo':money(c['saldo'])} for c in r.all('SELECT * FROM cuentas WHERE socio_id=?',(id,))]
def list_tipos():
    with transaction(False) as r: return [{**x,'monto':money(x['monto'])} for x in r.all('SELECT * FROM tipos_aporte')]
def list_creditos():
    with transaction(False) as r: return [{**x,'monto':money(x['monto']),'saldo':money(x['saldo'])} for x in r.all('SELECT * FROM creditos ORDER BY fecha DESC')]
