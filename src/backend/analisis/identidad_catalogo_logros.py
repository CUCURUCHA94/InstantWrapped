"""Define los hitos y recompensas de la colección de identidad."""

# Cada fila contiene identificador, título, meta, ranura y recompensa.
METAS = {
    'canciones': [
        ('primera_cancion', 'Primera canción', 1, 'avatar', 'corchea'),
        ('diez_canciones', 'Diez canciones', 10, 'color', 'verde'),
        ('veinticinco_canciones', 'Veinticinco canciones', 25, 'marco', 'cinta'),
        ('cincuenta_canciones', 'Cincuenta canciones', 50, 'titulo', 'melómano'),
        ('cien_canciones', 'Cien canciones', 100, 'fondo', 'pentagrama'),
        ('doscientas_cincuenta_canciones', 'Doscientas cincuenta canciones', 250,
         'color', 'cobre'),
        ('mil_canciones', 'Mil canciones', 1000, 'marco', 'ámbar'),
    ],
    'artistas': [
        ('cinco_artistas', 'Cinco artistas', 5, 'titulo', 'explorador'),
        ('diez_artistas', 'Diez artistas', 10, 'avatar', 'púa'),
        ('veinticinco_artistas', 'Veinticinco artistas', 25, 'marco', 'doble'),
        ('cincuenta_artistas', 'Cincuenta artistas', 50, 'insignia', 'escenario'),
        ('cien_artistas', 'Cien artistas', 100, 'titulo', 'coleccionista de voces'),
        ('doscientos_cincuenta_artistas', 'Doscientos cincuenta artistas', 250,
         'fondo', 'auditorio'),
    ],
    'albumes': [
        ('tres_albumes', 'Tres álbumes', 3, 'fondo', 'salón'),
        ('cinco_albumes', 'Cinco álbumes', 5, 'titulo', 'coleccionista'),
        ('diez_albumes', 'Diez álbumes', 10, 'avatar', 'disco'),
        ('veinticinco_albumes', 'Veinticinco álbumes', 25, 'color', 'vinilo'),
        ('cincuenta_albumes', 'Cincuenta álbumes', 50, 'marco', 'surco'),
    ],
    'generos': [
        ('tres_generos', 'Tres géneros', 3, 'insignia', 'paleta'),
        ('cinco_generos', 'Cinco géneros', 5, 'color', 'coral'),
        ('diez_generos', 'Diez géneros', 10, 'fondo', 'mosaico'),
        ('veinte_generos', 'Veinte géneros', 20, 'titulo', 'ecléctico'),
    ],
    'decadas': [
        ('dos_decadas', 'Dos décadas', 2, 'color', 'sepia'),
        ('tres_decadas', 'Tres décadas', 3, 'color', 'ámbar'),
        ('cuatro_decadas', 'Cuatro décadas', 4, 'marco', 'retro'),
    ],
    'origenes': [
        ('tres_origenes', 'Tres orígenes', 3, 'avatar', 'globo'),
        ('cinco_origenes', 'Cinco orígenes', 5, 'insignia', 'brújula'),
        ('diez_origenes', 'Diez orígenes', 10, 'fondo', 'mapamundi'),
    ],
    'colaboraciones': [
        ('colaboracion', 'Una colaboración', 1, 'insignia', 'acuerdo'),
        ('cinco_colaboraciones', 'Cinco colaboraciones', 5, 'avatar', 'dueto'),
        ('veinticinco_colaboraciones', 'Veinticinco colaboraciones', 25,
         'titulo', 'anfitrión'),
    ],
    'completos': [
        ('album_completo', 'Álbum completo', 1, 'marco', 'disco'),
        ('tres_albumes_completos', 'Tres álbumes completos', 3, 'insignia', 'álbum abierto'),
        ('diez_albumes_completos', 'Diez álbumes completos', 10, 'titulo', 'discoteca'),
    ],
    'retornos': [
        ('redescubrimiento', 'Reencuentro', 1, 'titulo', 'nostálgico'),
        ('cinco_retornos', 'Cinco reencuentros', 5, 'color', 'carmín'),
        ('veinticinco_retornos', 'Veinticinco reencuentros', 25, 'fondo', 'recuerdos'),
    ],
    'bisiestos': [('dia_bisiesto', 'Día bisiesto', 1, 'insignia', 'bisiesto')],
    'estrenos': [('estreno', 'En su estreno', 1, 'color', 'violeta')],
    'dias': [
        ('siete_dias', 'Siete días de escucha', 7, 'color', 'menta'),
        ('treinta_dias', 'Treinta días de escucha', 30, 'avatar', 'auricular'),
        ('cien_dias', 'Cien días de escucha', 100, 'titulo', 'habitual'),
    ],
    'meses': [
        ('tres_meses', 'Tres meses de escucha', 3, 'fondo', 'calendario'),
        ('doce_meses', 'Doce meses de escucha', 12, 'insignia', 'anual'),
        ('veinticuatro_meses', 'Veinticuatro meses de escucha', 24, 'marco', 'almanaque'),
    ],
    'anios': [
        ('dos_anios', 'Dos años de escucha', 2, 'color', 'cobalto'),
        ('cinco_anios', 'Cinco años de escucha', 5, 'titulo', 'cronista'),
    ],
    'racha': [
        ('racha_tres', 'Tres días seguidos', 3, 'insignia', 'chispa'),
        ('racha_siete', 'Siete días seguidos', 7, 'marco', 'semana'),
        ('racha_treinta', 'Treinta días seguidos', 30, 'titulo', 'constante'),
    ],
    'minutos': [
        ('una_hora', 'Una hora de escucha', 60, 'color', 'lima'),
        ('diez_horas', 'Diez horas de escucha', 600, 'avatar', 'metrónomo'),
        ('cien_horas', 'Cien horas de escucha', 6000, 'fondo', 'sala de escucha'),
    ],
    'dias_por_cancion': [
        ('cancion_diez_dias', 'Una canción en diez días', 10, 'insignia', 'estribillo'),
        ('cancion_cincuenta_dias', 'Una canción en cincuenta días', 50,
         'titulo', 'de memoria'),
    ],
    'dias_por_artista': [
        ('artista_diez_dias', 'Un artista en diez días', 10, 'marco', 'retrato'),
        ('artista_treinta_dias', 'Un artista en treinta días', 30, 'avatar', 'micrófono'),
    ],
    'artistas_dia': [
        ('cinco_artistas_dia', 'Cinco artistas en un día', 5, 'color', 'turquesa'),
        ('quince_artistas_dia', 'Quince artistas en un día', 15, 'fondo', 'cartel'),
    ],
    'canciones_sesion': [
        ('cinco_canciones_sesion', 'Cinco canciones en una sesión', 5, 'marco', 'lista'),
        ('quince_canciones_sesion', 'Quince canciones en una sesión', 15,
         'titulo', 'sesionista'),
    ],
    'noches': [('diez_noches', 'Diez noches de escucha', 10, 'fondo', 'medianoche')],
    'mananas': [('diez_mananas', 'Diez madrugadas de escucha', 10, 'color', 'amanecer')],
    'fines_semana': [('diez_fines_semana', 'Diez días de fin de semana', 10,
                      'avatar', 'sol')],
}

SECRETOS = {
    'redescubrimiento': 'Una canción vuelve después de una larga ausencia.',
    'diez_generos': 'Explora sonidos de familias diferentes.',
    'cinco_albumes': 'Visita distintos álbumes musicales.',
    'veinte_generos': 'Tu colección reúne estilos muy distintos.',
    'veinticinco_retornos': 'Vuelves a muchas canciones después de meses.',
    'cien_horas': 'Tu historial suma muchas horas de escucha.',
    'diez_noches': 'La música también suena después de medianoche.',
    'quince_canciones_sesion': 'Una sesión reúne muchas canciones distintas.',
}
ULTRASECRETOS = {'dia_bisiesto', 'estreno'}

REGLAS = {clave: campo for campo, filas in METAS.items()
          for clave, *_ in filas}
CATALOGO = {
    clave: ('ultrasecreto' if clave in ULTRASECRETOS else
            'secreto' if clave in SECRETOS else 'normal',
            titulo, meta, {ranura: premio}, SECRETOS.get(clave))
    for filas in METAS.values()
    for clave, titulo, meta, ranura, premio in filas
}
