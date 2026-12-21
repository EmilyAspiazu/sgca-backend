import os, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.repositories.db import transaction

# Cédulas sintéticas con dígito verificador válido, sin datos personales reales.
def cedula(n):
    p='09'+f'{n:07d}'
    total=sum((v*2-9 if v*2>9 else v*2) if i%2==0 else v for i,v in enumerate(map(int,p)))
    return p+str((10-total%10)%10)

class Integration(unittest.TestCase):
    def test_flujo_completo(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ.pop('DATABASE_URL',None); os.environ.update(SQLITE_PATH=str(Path(tmp)/'test.db'),ADMIN_PASSWORD='AdminTest123',CONSULTA_API_KEY='ConsultaTest123')
            with TestClient(app) as c:
                def call(method,path,body=None,token=None,code=200):
                    r=c.request(method,'/api/v1'+path,json=body,headers={'Authorization':'Bearer '+token} if token else {})
                    self.assertEqual(r.status_code,code,f'{method} {path}: {r.text[:700]}')
                    return r.json() if 'application/json' in r.headers.get('content-type','') else r.content
                self.assertEqual(c.get('/health').status_code,200)
                openapi=c.get('/openapi.json').json(); self.assertGreaterEqual(len(openapi['paths']),25); self.assertEqual(c.get('/docs').status_code,200)
                print('PASS: health, Swagger y OpenAPI de 25 rutas')
                admin=call('POST','/auth/login',{'username':'admin','password':'AdminTest123'})['access_token']; tokens={}
                for i,(name,role) in enumerate([('cajero','Cajero'),('oficial','Oficial de credito'),('contador','Contador'),('directivo','Directivo')],1):
                    call('POST','/usuarios',{'cedula':cedula(i),'nombre':name.title(),'correo':name+'@ejemplo.test','username':name,'password':'ClaveDemo123','rol':role},admin,201)
                    tokens[name]=call('POST','/auth/login',{'username':name,'password':'ClaveDemo123'})['access_token']
                ca,of,co,di=[tokens[x] for x in ['cajero','oficial','contador','directivo']]
                person={'cedula':cedula(100),'nombres':'Socio','apellidos':'Demostracion','nacimiento':'1995-01-01','direccion':'Direccion ficticia','telefono':'0990000000','correo':'socio@ejemplo.test'}
                call('POST','/socios',person,admin,403); call('POST','/socios',{**person,'cedula':'123'},ca,400)
                so=call('POST','/socios',person,ca,201); call('POST','/socios',person,ca,409); self.assertEqual(len(so['cuentas']),2)
                ah, ap=[x['numero'] for x in so['cuentas']]; self.assertEqual(len(call('GET','/socios?q=Socio',token=ca)),1)
                print('PASS: login, autorización por rol, validación cédula, duplicados y dos cuentas')
                base={'numero_cuenta':ah,'tipo':'DEPOSITO','monto':'100.00','respaldo':'TEST-1'}
                mov=call('POST','/movimientos',base,ca,201); self.assertEqual(mov['saldo'],'100.00')
                call('POST','/movimientos',{**base,'tipo':'RETIRO','monto':'101.00'},ca,409)
                self.assertEqual(call('POST','/movimientos',{**base,'tipo':'RETIRO','monto':'20.00'},ca,201)['saldo'],'80.00')
                call('POST','/movimientos',{**base,'monto':'0'},ca,422)
                api='ConsultaTest123'; path=f'/cuentas/movimientos?cedula={person["cedula"]}&cuenta={ah}'
                call('GET',path,token='incorrecto',code=401); self.assertEqual(call('GET',path,token=api)['saldoActual'],'80.00')
                call('GET',f'/cuentas/movimientos?cedula={cedula(999)}&cuenta={ah}',token=api,code=404)
                for _ in range(3):call('POST','/movimientos',{**base,'monto':'1.00'},ca,201)
                self.assertEqual(len(call('GET',path,token=api)['movimientos']),3)
                self.assertTrue(call('GET',f'/movimientos/{mov["id"]}/comprobante',token=ca).startswith(b'%PDF'))
                ti=call('POST','/tipos-aporte',{'nombre':'Mensual','monto':'10.00','periodicidad':'Mensual'},admin,201)
                call('POST','/movimientos',{**base,'numero_cuenta':ap,'monto':'10.00','tipo_aporte_id':ti['id']},ca,201)
                call('POST','/movimientos',{**base,'numero_cuenta':ap,'tipo':'RETIRO','monto':'1.00'},ca,409)
                print('PASS: depósitos, retiros, saldo insuficiente, aporte, comprobante PDF y consulta de tres movimientos')
                cr=call('POST','/creditos',{'socio_id':so['id'],'monto':'120.00','plazo':3,'destino':'Demo','garante':'Demo','metodo':'FRANCES'},of,201)
                call('POST',f'/creditos/{cr["id"]}/entrega',{'respaldo':'ENT-0'},ca,409); call('PATCH',f'/creditos/{cr["id"]}/decision',{'aprobado':True,'observacion':'Aprobacion demo'},di)
                call('POST',f'/creditos/{cr["id"]}/entrega',{'respaldo':'ENT-1'},ca); qs=call('GET',f'/creditos/{cr["id"]}/amortizacion',token=of); self.assertEqual(len(qs),3)
                pay=call('POST',f'/creditos/{cr["id"]}/pagos',{'cuota_id':qs[0]['id'],'monto':qs[0]['cuota'],'respaldo':'PAG-1'},ca); self.assertGreater(float(pay['capital']),0)
                call('POST',f'/caja/transacciones/{pay["diario"]}/reverso',token=co)
                rev=call('POST',f'/caja/transacciones/{mov["comprobante"]}/reverso',token=co,code=409) # disponible menos que depósito inicial
                extra=call('POST','/caja/transacciones',{'tipo':'INGRESO','concepto':'Ingreso demo','monto':'10.00','codigo_contraparte':'4.2.01','respaldo':'REC'},ca,201)
                call('POST',f'/caja/transacciones/{extra["id"]}/reverso',token=co); call('POST',f'/caja/transacciones/{extra["id"]}/reverso',token=co,code=409)
                print('PASS: solicitud, aprobación, desembolso, amortización, pago y reversos')
                diario=call('GET','/reportes/libro-diario',token=co); self.assertTrue(diario)
                self.assertGreater(len(call('GET','/reportes/cartera-creditos',token=di)),0)
                self.assertGreater(len(call('GET',f'/reportes/historial-ahorros?socio_id={so["id"]}',token=ca)),0)
                self.assertGreater(len(call('GET','/reportes/resumen-aportaciones',token=di)),0)
                self.assertTrue(call('GET','/reportes/libro-diario?formato=pdf',token=co).startswith(b'%PDF')); self.assertTrue(call('GET','/reportes/libro-diario?formato=xlsx',token=co).startswith(b'PK'))
                with transaction(False) as r:
                    self.assertFalse(r.all('SELECT diario_id FROM detalles GROUP BY diario_id HAVING SUM(debe)<>SUM(haber)'))
                print('PASS: cuatro reportes, PDF, Excel y todos los asientos balanceados')
                call('POST','/caja/cierres',{'contado':'0.00'},ca); call('POST','/movimientos',base,ca,409); self.assertTrue(call('GET','/bitacora',token=admin))
                for _ in range(5):call('POST','/auth/login',{'username':'oficial','password':'incorrecto'},code=401)
                call('POST','/auth/login',{'username':'oficial','password':'ClaveDemo123'},code=401); call('POST','/auth/logout',token=ca); call('GET','/auth/me',token=ca,code=401)
                print('PASS: cierre diario, bitácora, bloqueo de cinco intentos y logout')
if __name__=='__main__':unittest.main()
