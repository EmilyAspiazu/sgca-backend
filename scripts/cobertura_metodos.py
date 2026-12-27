"""Resume la cobertura por método a partir de `coverage json` (sin dependencias adicionales).

Un método cuenta como cubierto si las pruebas ejecutaron su cuerpo. En los métodos de una sola
línea (`def f(): return x`) importar el módulo ya marca la línea como ejecutada, así que se
exige además que se haya recorrido su salida (cobertura de ramas): si no, sería cobertura aparente.
"""
import json


def cubierto(d):
    lineas = d['executed_lines'] + d['missing_lines']
    if not d['executed_lines']:
        return False
    if len(lineas) == 1:
        return not any(destino < 0 for _, destino in d['missing_branches'])
    return True


archivos = json.load(open('coverage.json', encoding='utf-8'))['files']
total = cubiertos = 0
print(f'{"Módulo":<32}{"Métodos":>8}{"Cubiertos":>11}{"%":>8}')
for ruta, datos in sorted(archivos.items()):
    metodos = {n: d for n, d in datos['functions'].items() if n}
    if not metodos:
        continue
    si = sum(cubierto(d) for d in metodos.values())
    total += len(metodos); cubiertos += si
    print(f'{ruta:<32}{len(metodos):>8}{si:>11}{100 * si / len(metodos):>7.1f}%')
print(f'{"TOTAL":<32}{total:>8}{cubiertos:>11}{100 * cubiertos / total:>7.1f}%')
