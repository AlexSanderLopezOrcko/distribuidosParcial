
import csv
from datetime import datetime, time
from decimal import Decimal
from django.db.models import Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from .forms import FormNewPrestamo, FormNuevaAmortizacion
from .models import Prestamo, Amortizacion
from dateutil.relativedelta import relativedelta


def saldo_prestamo(prestamo):
    pagado = prestamo.amortizaciones.aggregate(t=Sum('capital'))['t'] or Decimal('0')
    return Decimal(prestamo.monto) - pagado


def resumen_prestamo(prestamo):
    amortizaciones = prestamo.amortizaciones.select_related('cajera__persona')
    t = amortizaciones.aggregate(c=Sum('capital'), i=Sum('interes'))
    capital_pagado = t['c'] or Decimal('0')
    interes_pagado = t['i'] or Decimal('0')
    monto = Decimal(prestamo.monto)
    return {
        'p': prestamo,
        'amortizaciones': amortizaciones,
        'capital_pagado': capital_pagado,
        'interes_pagado': interes_pagado,
        'total_pagado': capital_pagado + interes_pagado,
        'saldo': max(monto - capital_pagado, Decimal('0')),
        'cuotas_pagadas': amortizaciones.count(),
        'cuotas_pendientes': max(prestamo.plazo - amortizaciones.count(), 0),
        'porcentaje': (capital_pagado * 100 / monto).quantize(Decimal('0.01')) if monto else Decimal('0'),
    }


def estado_prestamos(request):
    filtro = request.GET.get('estado', 'todos')
    prestamos = Prestamo.objects.select_related('socio__persona')
    if filtro == 'vigentes':
        prestamos = prestamos.filter(vigente=True)
    elif filtro == 'cancelados':
        prestamos = prestamos.filter(vigente=False)
    estados = [resumen_prestamo(p) for p in prestamos]
    return render(request, 'prestamos/estados.html', {
        'estados': estados,
        'filtro': filtro,
        'total_monto': sum((Decimal(e['p'].monto) for e in estados), Decimal('0')),
        'total_capital': sum((e['capital_pagado'] for e in estados), Decimal('0')),
        'total_interes': sum((e['interes_pagado'] for e in estados), Decimal('0')),
        'total_saldo': sum((e['saldo'] for e in estados), Decimal('0')),
    })


def estado_prestamo(request, prestamo_id):
    prestamo = get_object_or_404(Prestamo.objects.select_related('socio__persona'), pk=prestamo_id)
    return render(request, 'prestamos/estado_detalle.html', resumen_prestamo(prestamo))


def index_prestamos(request):
    prestamos = Prestamo.objects.select_related('socio__persona')
    filas = [{'p': p, 'saldo': saldo_prestamo(p)} for p in prestamos]
    return render(request, 'prestamos/index.html', {'filas': filas})


def prestamos_vigentes(request):
    prestamos = Prestamo.objects.filter(vigente=True).select_related('socio__persona')
    filas = [{'p': p, 'saldo': saldo_prestamo(p)} for p in prestamos]
    return render(request, 'prestamos/vigentes.html', {'filas': filas})


def lista_amortizaciones(request, prestamo_id=None):
    amortizaciones = Amortizacion.objects.select_related(
        'prestamo__socio__persona', 'cajera__persona')
    prestamo = None
    if prestamo_id is not None:
        prestamo = get_object_or_404(Prestamo, pk=prestamo_id)
        amortizaciones = amortizaciones.filter(prestamo=prestamo)
    total_capital = amortizaciones.aggregate(t=Sum('capital'))['t'] or 0
    total_interes = amortizaciones.aggregate(t=Sum('interes'))['t'] or 0
    return render(request, 'prestamos/amortizaciones.html', {
        'amortizaciones': amortizaciones,
        'prestamo': prestamo,
        'total_capital': total_capital,
        'total_interes': total_interes,
    })


def nueva_amortizacion(request, prestamo_id):
    prestamo = get_object_or_404(Prestamo, pk=prestamo_id)
    saldo = saldo_prestamo(prestamo)

    if not prestamo.vigente or saldo <= 0:
        return render(request, 'prestamos/nueva_amortizacion.html', {
            'prestamo': prestamo, 'saldo': saldo, 'cerrado': True})

    if request.method == 'POST':
        form = FormNuevaAmortizacion(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            if d['capital'] > saldo:
                form.add_error('capital', f'El capital no puede superar el saldo (Bs. {saldo:.2f}).')
            elif d['capital'] + d['interes'] <= 0:
                form.add_error(None, 'El pago debe ser mayor a cero.')
            else:
                Amortizacion.objects.create(
                    prestamo=prestamo, capital=d['capital'],
                    interes=d['interes'], cajera=d['cajera'],
                    fecha=datetime.combine(d['fecha'], time.min))
                if saldo - d['capital'] <= 0:
                    prestamo.vigente = False
                    prestamo.save()
                return redirect('amortizaciones_prestamo', prestamo_id=prestamo.id)
    else:
        interes = (saldo * prestamo.tasa_interes / 12 / 100).quantize(Decimal('0.01'))
        capital = min(max(cuota_fija(prestamo) - interes, Decimal('0')), saldo).quantize(Decimal('0.01'))
        form = FormNuevaAmortizacion(initial={'capital': capital, 'interes': interes})

    return render(request, 'prestamos/nueva_amortizacion.html', {
        'form': form, 'prestamo': prestamo, 'saldo': saldo})


def nuevo_prestamo(request):
    if request.method == 'GET':
        form = FormNewPrestamo()

    else:
        form = FormNewPrestamo(request.POST)

        if form.is_valid():
            datos = form.cleaned_data

            prestamo = Prestamo.objects.create(
                monto=datos['monto'],
                plazo=datos['plazo'],
                tasa_interes=datos['tasa_interes'],
                fecha=datos['fecha'],
                socio=datos['socio']
            )

            return redirect('plan_pagos', prestamo_id=prestamo.id)

    return render(
        request,
        'prestamos/nuevo.html',
        {'form': form}
    )


def cuota_fija(prestamo):
    """Cuota mensual fija (sistema francés)."""
    monto = Decimal(prestamo.monto)
    r = Decimal(prestamo.tasa_interes) / 12 / 100
    if r == 0:
        return (monto / prestamo.plazo).quantize(Decimal('0.01'))
    factor = (1 + r) ** prestamo.plazo
    return (monto * r * factor / (factor - 1)).quantize(Decimal('0.01'))


def calcular_plan(prestamo):
    """Plan de pagos: cuota fija; el interés baja y el capital sube cada mes."""
    saldo = Decimal(prestamo.monto)
    plazo = prestamo.plazo
    cuota = cuota_fija(prestamo)
    tasa = Decimal(prestamo.tasa_interes)
    cuotas = []

    for p in range(1, plazo + 1):
        interes = (saldo * tasa / 12 / 100).quantize(Decimal('0.01'))
        capital_cuota = cuota - interes if p < plazo else saldo
        saldo = saldo - capital_cuota
        cuotas.append({
            'numero': p,
            'capital': capital_cuota,
            'interes': interes,
            'amortizacion': capital_cuota + interes,
            'saldo': saldo,
            'fecha': prestamo.fecha + relativedelta(months=p),
        })

    return cuotas


def plan_pagos(request, prestamo_id):
    prestamo = get_object_or_404(Prestamo, pk=prestamo_id)
    cuotas = calcular_plan(prestamo)
    total_interes = sum(c['interes'] for c in cuotas)
    return render(request, 'prestamos/plan_pagos.html', {
        'prestamo': prestamo,
        'cuotas': cuotas,
        'total_interes': total_interes,
        'total_pagar': Decimal(prestamo.monto) + total_interes,
    })


def descargar_plan_pagos(request, prestamo_id):
    """Descarga el plan como CSV (se abre directamente en Excel)."""
    prestamo = get_object_or_404(Prestamo, pk=prestamo_id)
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="plan_pagos_{prestamo.id}.csv"'
    response.write('﻿')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Nro', 'Capital', 'Interes', 'Amortizacion', 'Saldo', 'Fecha'])
    writer.writerow([0, '', '', '', prestamo.monto, prestamo.fecha.strftime('%d/%m/%Y')])
    for c in calcular_plan(prestamo):
        writer.writerow([c['numero'], c['capital'], c['interes'], c['amortizacion'],
                         c['saldo'], c['fecha'].strftime('%d/%m/%Y')])
    return response
