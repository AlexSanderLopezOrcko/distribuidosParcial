
from django.urls import path
from . import views

urlpatterns = [
    path('', views.index_prestamos, name='index_prestamos'),
    path('nuevo/', views.nuevo_prestamo, name='nuevo_prestamos'),
    path('<int:prestamo_id>/plan/', views.plan_pagos, name='plan_pagos'),
    path('<int:prestamo_id>/plan/descargar/', views.descargar_plan_pagos, name='descargar_plan_pagos'),
    path('estados/', views.estado_prestamos, name='estado_prestamos'),
    path('<int:prestamo_id>/estado/', views.estado_prestamo, name='estado_prestamo'),
    path('vigentes/', views.prestamos_vigentes, name='prestamos_vigentes'),
    path('amortizaciones/', views.lista_amortizaciones, name='lista_amortizaciones'),
    path('<int:prestamo_id>/amortizaciones/', views.lista_amortizaciones, name='amortizaciones_prestamo'),
    path('<int:prestamo_id>/amortizar/', views.nueva_amortizacion, name='nueva_amortizacion'),
]
